-- =====================================================================
-- Vistas de cobertura y calidad informativa (F9 y propuesta adicional)
--
-- Regla: la cobertura informativa se mide SEPARADA de los indicadores de
-- acontecimientos. Pocas noticias sobre una comuna no significa pocos
-- acontecimientos: puede significar que nadie la cubre.
-- Ninguna vista combina los componentes en una puntuación global.
-- =====================================================================

-- Cobertura por comuna: cuántos medios y grupos distintos hablan de ella,
-- separando "ocurrió en" del resto de relaciones.
create view v_cobertura_comuna
with (security_invoker = true) as
select
    c.id                                                           as comuna_id,
    c.nombre                                                       as comuna,
    c.provincia,
    count(distinct nc.noticia_id)                                  as noticias_total,
    count(distinct nc.noticia_id) filter (where nc.tipo_relacion = 'ocurrio_en') as noticias_ocurrio_en,
    count(distinct n.fuente_id)                                    as fuentes_distintas,
    count(distinct f.grupo_editorial_id)                           as grupos_editoriales_distintos,
    count(distinct n.fuente_id) filter (where f.ambito in ('regional', 'comunal')) as fuentes_locales,
    (select count(*) from fuente_comunas fc where fc.comuna_id = c.id)            as fuentes_declaran_cobertura,
    min(n.fecha_publicacion)                                       as primera_publicacion,
    max(n.fecha_publicacion)                                       as ultima_publicacion
from comunas c
left join noticia_comunas nc on nc.comuna_id = c.id
left join noticias n         on n.id = nc.noticia_id
left join fuentes f          on f.id = n.fuente_id
group by c.id, c.nombre, c.provincia;

-- Cobertura por fuente: desde cuándo hay datos (sesgo de supervivencia /
-- historial corto) y cuántas comunas cubre en la práctica.
create view v_cobertura_fuente
with (security_invoker = true) as
select
    f.id                                    as fuente_id,
    f.nombre                                as fuente,
    f.ambito,
    g.nombre                                as grupo_editorial,
    min(e.fecha_inicio)                     as primera_extraccion,
    max(e.fecha_inicio)                     as ultima_extraccion,
    count(distinct e.id)                    as extracciones,
    count(distinct e.id) filter (where e.estado = 'fallida') as extracciones_fallidas,
    (select count(*) from noticias n where n.fuente_id = f.id)                           as noticias,
    (select min(n.fecha_publicacion) from noticias n where n.fuente_id = f.id)           as publicacion_mas_antigua,
    (select count(distinct nc.comuna_id)
       from noticias n join noticia_comunas nc on nc.noticia_id = n.id
      where n.fuente_id = f.id)                                                          as comunas_observadas
from fuentes f
left join grupos_editoriales g on g.id = f.grupo_editorial_id
left join extracciones e       on e.fuente_id = f.id
group by f.id, f.nombre, f.ambito, g.nombre;

-- Calidad informativa territorial: componentes por separado (nunca un
-- único puntaje que esconda una cobertura deficiente).
create view v_calidad_informativa_comuna
with (security_invoker = true) as
with ev as (
    select distinct ec.comuna_id, e.id, e.estado_corroboracion
    from evento_comunas ec
    join eventos e on e.id = ec.evento_id
    where ec.tipo_relacion = 'ocurrio_en'
)
select
    cc.comuna_id,
    cc.comuna,
    -- Diversidad e independencia
    cc.fuentes_distintas,
    cc.grupos_editoriales_distintos,
    cc.fuentes_locales,
    -- Acontecimientos y corroboración
    (select count(*) from ev where ev.comuna_id = cc.comuna_id)                                         as eventos_ocurrio_en,
    (select count(*) from ev where ev.comuna_id = cc.comuna_id and ev.estado_corroboracion = 'alta')     as eventos_corroboracion_alta,
    (select count(*) from ev where ev.comuna_id = cc.comuna_id and ev.estado_corroboracion = 'pendiente') as eventos_pendientes,
    (select count(*) from ev where ev.comuna_id = cc.comuna_id and ev.estado_corroboracion = 'contradictoria') as eventos_contradictorios,
    -- Precisión geográfica: confianza media de las asignaciones "ocurrió en"
    (select round(avg(nc.confianza), 3) from noticia_comunas nc
      where nc.comuna_id = cc.comuna_id and nc.tipo_relacion = 'ocurrio_en')                            as confianza_geografica_media,
    -- Revisiones humanas sobre asignaciones de esta comuna
    (select count(*) from revisiones r
      where r.entidad = 'noticia_comunas'
        and (r.valor_automatico ->> 'comuna_id' = cc.comuna_id::text
             or r.valor_corregido ->> 'comuna_id' = cc.comuna_id::text))                                 as revisiones,
    -- Cobertura temporal
    cc.primera_publicacion,
    cc.ultima_publicacion
from v_cobertura_comuna cc;
