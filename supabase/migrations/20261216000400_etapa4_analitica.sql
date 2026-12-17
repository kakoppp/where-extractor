-- =====================================================================
-- Etapa 4: preparación analítica
--
-- Reglas que todas estas vistas respetan:
--   * Se cuentan ACONTECIMIENTOS, no publicaciones (las publicaciones van en
--     columnas aparte, como medida de cobertura, nunca de actividad).
--   * Sólo cuenta una comuna si el hecho 'ocurrió en' ella, con confianza
--     >= 0.5 y sin rechazo humano. Mencionarla no suma.
--   * Los acontecimientos con corroboración 'contradictoria' se excluyen de
--     los conteos de actividad (se informan aparte).
--   * El sentimiento NO se agrega por comuna: describe textos, no territorios.
--   * Cada indicador de calidad se muestra por separado, sin puntaje global.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Períodos de cobertura (sesgo de supervivencia / historial corto).
-- Una semana es 'suficiente' si hubo extracciones al menos 6 de sus 7 días
-- y al menos el 80% de las fuentes activas se extrajo con éxito.
-- ---------------------------------------------------------------------
create view v_periodos_cobertura
with (security_invoker = true) as
with semanas as (
    select generate_series(
        date_trunc('week', coalesce((select min(fecha_inicio) from extracciones), now())),
        date_trunc('week', now()), interval '1 week')::date as semana
),
activas as (
    select count(distinct f.id) as n
    from fuentes f join fuente_canales c on c.fuente_id = f.id
    where f.activo and c.activo
)
select
    s.semana,
    count(distinct date_trunc('day', e.fecha_inicio))                            as dias_con_extraccion,
    count(distinct e.fuente_id) filter (where e.estado in ('exitosa', 'parcial')) as fuentes_extraidas,
    (select n from activas)                                                       as fuentes_activas,
    count(e.id) filter (where e.estado = 'fallida')                               as extracciones_fallidas,
    (select count(*) from noticias n where date_trunc('week', n.fecha_publicacion)::date = s.semana) as noticias_publicadas,
    (count(distinct date_trunc('day', e.fecha_inicio)) >= 6
     and count(distinct e.fuente_id) filter (where e.estado in ('exitosa', 'parcial'))
         >= 0.8 * greatest((select n from activas), 1))                           as cobertura_suficiente
from semanas s
left join extracciones e on date_trunc('week', e.fecha_inicio)::date = s.semana
group by s.semana
order by s.semana;

-- ---------------------------------------------------------------------
-- Acontecimientos listos para análisis: una fila por (acontecimiento,
-- comuna donde ocurrió). 'peso' reparte el acontecimiento entre sus
-- comunas para que cada hecho sume exactamente 1.
-- ---------------------------------------------------------------------
create view v_eventos_analitica
with (security_invoker = true) as
with miembros as (
    select en.evento_id,
           count(*)                                                        as publicaciones,
           count(distinct n.fuente_id)                                     as medios,
           count(distinct coalesce(f.grupo_editorial_id::text, f.id::text)) as grupos_independientes,
           count(distinct n.fuente_id) filter (where f.ambito in ('regional', 'comunal')) as medios_locales,
           min(n.fecha_publicacion)                                        as primera_publicacion
    from evento_noticias en
    join noticias n on n.id = en.noticia_id and n.estado <> 'retirada'
    join fuentes f on f.id = n.fuente_id
    group by en.evento_id
),
temas as (
    select en.evento_id, array_agg(distinct c.slug order by c.slug) as categorias
    from evento_noticias en
    join noticia_categorias nc on nc.noticia_id = en.noticia_id and not nc.rechazada
    join categorias c on c.id = nc.categoria_id
    group by en.evento_id
),
lugares as (
    select ec.*, count(*) over (partition by ec.evento_id) as comunas_del_evento
    from evento_comunas ec
    where ec.tipo_relacion = 'ocurrio_en' and not ec.rechazada and ec.confianza >= 0.5
)
select
    e.id                         as evento_id,
    e.titulo,
    e.tipo_evento,
    coalesce(t.categorias, '{}') as categorias,
    e.fecha_evento,
    e.fecha_evento_precision,
    date_trunc('week', e.fecha_evento)::date as semana,
    e.estado_corroboracion,
    e.importancia,
    e.gravedad,
    e.alcance_territorial,
    e.personas_afectadas,
    l.comuna_id,
    c.nombre                     as comuna,
    c.codigo_ine,
    c.provincia,
    l.confianza                  as confianza_geografica,
    case when l.comuna_id is null then null else 1.0 / l.comunas_del_evento end as peso,
    m.publicaciones,
    m.medios,
    m.grupos_independientes,
    m.medios_locales,
    m.primera_publicacion,
    -- Días entre el hecho y su primera publicación (hechos antiguos que circulan tarde)
    (m.primera_publicacion at time zone 'America/Santiago')::date - e.fecha_evento as dias_hasta_publicacion
from eventos e
join miembros m on m.evento_id = e.id
left join temas t on t.evento_id = e.id
left join lugares l on l.evento_id = e.id
left join comunas c on c.id = l.comuna_id;

-- ---------------------------------------------------------------------
-- Métricas por comuna y categoría (acumuladas). Acontecimientos y
-- publicaciones en columnas separadas.
-- ---------------------------------------------------------------------
create view v_metricas_comuna_categoria
with (security_invoker = true) as
select
    a.comuna_id,
    a.comuna,
    cat                                                     as categoria,
    round(sum(a.peso) filter (where a.estado_corroboracion <> 'contradictoria'), 2) as acontecimientos,
    round(sum(a.peso) filter (where a.estado_corroboracion = 'alta'), 2)           as acontecimientos_corroboracion_alta,
    round(sum(a.peso) filter (where a.estado_corroboracion = 'contradictoria'), 2) as acontecimientos_contradictorios,
    round(sum(a.peso) filter (where a.importancia = 'alta'), 2)                    as acontecimientos_importancia_alta,
    sum(a.publicaciones)                                    as publicaciones_cobertura,
    min(a.fecha_evento)                                     as desde,
    max(a.fecha_evento)                                     as hasta
from v_eventos_analitica a
cross join lateral unnest(case when cardinality(a.categorias) = 0 then array['sin_categoria'] else a.categorias end) as cat
where a.comuna_id is not null
group by a.comuna_id, a.comuna, cat;

-- ---------------------------------------------------------------------
-- Serie semanal comuna x categoría para Machine Learning. Incluye las
-- semanas y combinaciones SIN acontecimientos (ceros explícitos) y las
-- variables de cobertura, para que un modelo no confunda "sin noticias"
-- con "sin acontecimientos".
-- ---------------------------------------------------------------------
create view v_serie_semanal
with (security_invoker = true) as
with base as (
    select a.semana, a.comuna_id, cat as categoria, a.peso, a.estado_corroboracion, a.importancia, a.publicaciones
    from v_eventos_analitica a
    cross join lateral unnest(case when cardinality(a.categorias) = 0 then array['sin_categoria'] else a.categorias end) as cat
    where a.comuna_id is not null and a.semana is not null
),
categorias_todas as (
    select slug as categoria from categorias union all select 'sin_categoria'
),
cobertura_comuna as (
    select date_trunc('week', n.fecha_publicacion)::date as semana, nc.comuna_id,
           count(distinct n.fuente_id) as fuentes_mencionan
    from noticia_comunas nc join noticias n on n.id = nc.noticia_id
    where not nc.rechazada and n.estado <> 'retirada'
    group by 1, 2
)
select
    p.semana,
    c.id          as comuna_id,
    c.nombre      as comuna,
    c.codigo_ine,
    k.categoria,
    coalesce(round(sum(b.peso) filter (where b.estado_corroboracion <> 'contradictoria'), 2), 0) as acontecimientos,
    coalesce(round(sum(b.peso) filter (where b.estado_corroboracion = 'alta'), 2), 0)           as acontecimientos_corroboracion_alta,
    coalesce(round(sum(b.peso) filter (where b.importancia = 'alta'), 2), 0)                    as acontecimientos_importancia_alta,
    coalesce(sum(b.publicaciones), 0)                                                           as publicaciones,
    -- Variables de control de cobertura
    coalesce(max(cc.fuentes_mencionan), 0) as fuentes_que_mencionan_comuna,
    p.fuentes_extraidas,
    p.fuentes_activas,
    p.cobertura_suficiente
from v_periodos_cobertura p
cross join comunas c
cross join categorias_todas k
left join base b on b.semana = p.semana and b.comuna_id = c.id and b.categoria = k.categoria
left join cobertura_comuna cc on cc.semana = p.semana and cc.comuna_id = c.id
group by p.semana, c.id, c.nombre, c.codigo_ine, k.categoria, p.fuentes_extraidas, p.fuentes_activas, p.cobertura_suficiente;

-- ---------------------------------------------------------------------
-- Indicadores globales de calidad de datos (una fila).
-- ---------------------------------------------------------------------
create view v_calidad_datos
with (security_invoker = true) as
with n as (select * from noticias where estado <> 'retirada')
select
    (select count(*) from n)                                                                   as noticias,
    (select count(*) from noticias where estado = 'retirada')                                  as noticias_retiradas,
    round(100.0 * (select count(*) from n where fecha_publicacion is not null) / greatest((select count(*) from n), 1), 1) as pct_con_fecha_publicacion,
    round(100.0 * (select count(*) from n where fecha_evento_precision = 'exacta') / greatest((select count(*) from n), 1), 1) as pct_fecha_evento_exacta,
    round(100.0 * (select count(*) from n where exists (select 1 from noticia_categorias x where x.noticia_id = n.id and not x.rechazada))
          / greatest((select count(*) from n), 1), 1)                                          as pct_con_categoria,
    round(100.0 * (select count(*) from n where exists (select 1 from noticia_comunas x where x.noticia_id = n.id
          and x.tipo_relacion = 'ocurrio_en' and not x.rechazada)) / greatest((select count(*) from n), 1), 1) as pct_con_comuna_ocurrio_en,
    (select count(*) from eventos)                                                             as acontecimientos,
    round((select count(*) from evento_noticias)::numeric / greatest((select count(*) from eventos), 1), 2) as publicaciones_por_acontecimiento,
    (select count(*) from eventos where estado_corroboracion = 'alta')                         as corroboracion_alta,
    (select count(*) from eventos where estado_corroboracion = 'limitada')                     as corroboracion_limitada,
    (select count(*) from eventos where estado_corroboracion = 'pendiente')                    as corroboracion_pendiente,
    (select count(*) from eventos where estado_corroboracion = 'contradictoria')               as corroboracion_contradictoria,
    (select count(*) from fuentes f where f.activo and exists (select 1 from fuente_canales c where c.fuente_id = f.id and c.activo)) as fuentes_activas,
    (select count(*) from fuentes where activo and ambito in ('regional', 'comunal'))          as fuentes_locales,
    (select count(*) from grupos_editoriales where not verificado)                             as grupos_sin_verificar,
    round(100.0 * (select count(*) from extracciones where estado = 'fallida' and fecha_inicio > now() - interval '7 days')
          / greatest((select count(*) from extracciones where fecha_inicio > now() - interval '7 days'), 1), 1) as pct_extracciones_fallidas_7d,
    (select count(*) from revisiones)                                                          as revisiones_humanas,
    (select min(fecha_inicio) from extracciones)                                               as datos_desde,
    (select count(*) from v_periodos_cobertura where cobertura_suficiente)                     as semanas_con_cobertura_suficiente,
    (select count(*) from v_periodos_cobertura)                                                as semanas_totales;

-- ---------------------------------------------------------------------
-- Calidad informativa territorial (propuesta adicional del diseño):
-- componentes por separado, NUNCA una puntuación global.
-- ---------------------------------------------------------------------
drop view v_calidad_informativa_comuna;
create view v_calidad_informativa_comuna
with (security_invoker = true) as
with ev as (
    select comuna_id, evento_id, estado_corroboracion, publicaciones, peso
    from v_eventos_analitica where comuna_id is not null
)
select
    cc.comuna_id,
    cc.comuna,
    -- Diversidad e independencia de fuentes
    cc.fuentes_distintas,
    cc.grupos_editoriales_distintos,
    cc.fuentes_locales,
    cc.fuentes_declaran_cobertura,
    -- Acontecimientos y corroboración
    coalesce((select round(sum(peso), 2) from ev where ev.comuna_id = cc.comuna_id), 0)        as acontecimientos,
    (select round(100.0 * count(*) filter (where estado_corroboracion = 'alta') / nullif(count(*), 0), 1)
       from ev where ev.comuna_id = cc.comuna_id)                                              as pct_corroboracion_alta,
    (select count(*) from ev where ev.comuna_id = cc.comuna_id and estado_corroboracion in ('pendiente', 'contradictoria')) as acontecimientos_por_revisar,
    -- Duplicación: publicaciones por acontecimiento
    (select round(avg(publicaciones), 2) from ev where ev.comuna_id = cc.comuna_id)            as publicaciones_por_acontecimiento,
    -- Precisión geográfica
    (select round(avg(nc.confianza), 3) from noticia_comunas nc
      where nc.comuna_id = cc.comuna_id and nc.tipo_relacion = 'ocurrio_en' and not nc.rechazada) as confianza_geografica_media,
    (select count(*) from noticia_comunas nc
      where nc.comuna_id = cc.comuna_id and nc.tipo_relacion = 'ocurrio_en' and not nc.rechazada
        and nc.metodo <> 'manual' and nc.confianza < 0.6)                                      as asignaciones_dudosas,
    (select count(*) from revisiones r
      where r.entidad = 'noticia_comunas'
        and (r.valor_automatico ->> 'comuna_id' = cc.comuna_id::text
             or r.valor_corregido ->> 'comuna_id' = cc.comuna_id::text))                       as revisiones_humanas,
    -- Cobertura temporal
    cc.primera_publicacion,
    cc.ultima_publicacion,
    (select count(*) from v_periodos_cobertura where cobertura_suficiente)                     as semanas_con_cobertura_suficiente
from v_cobertura_comuna cc;
