-- =====================================================================
-- Etapa 3: validación y mitigación (F5, F7, F10, F12)
-- =====================================================================

-- ---------------------------------------------------------------------
-- Revisión humana (F12): una corrección que QUITA un resultado automático
-- se guarda como fila 'manual' con rechazada = true. Así, si el NLP vuelve
-- a correr, no puede volver a insertar esa misma asignación (choca con la
-- clave primaria) y las vistas la excluyen.
-- ---------------------------------------------------------------------
alter table noticia_comunas    add column rechazada boolean not null default false;
alter table noticia_categorias add column rechazada boolean not null default false;
alter table evento_comunas     add column rechazada boolean not null default false;

-- Estado de corroboración fijado por una persona: el cálculo automático no lo pisa.
alter table eventos
    add column corroboracion_manual boolean not null default false,
    add column importancia_detalle  jsonb,
    add column evaluado_en          timestamptz;

-- ---------------------------------------------------------------------
-- Corroboración (F5): de qué fuente original sale la información de cada
-- publicación ("según Carabineros") y qué cifras declara.
-- ---------------------------------------------------------------------
alter table noticias
    add column fuentes_citadas  text[] not null default '{}',
    add column cifras           jsonb,               -- {"detenidos": 2, "fallecidos": 1}
    -- Detección de noticias retiradas (F10)
    add column http_estado      integer,
    add column retirada_en      timestamptz;

-- ---------------------------------------------------------------------
-- Las vistas de cobertura deben ignorar asignaciones rechazadas y
-- noticias retiradas.
-- ---------------------------------------------------------------------
create or replace view v_cobertura_comuna
with (security_invoker = true) as
select
    c.id                                                           as comuna_id,
    c.nombre                                                       as comuna,
    c.provincia,
    count(distinct n.id)                                           as noticias_total,
    count(distinct n.id) filter (where nc.tipo_relacion = 'ocurrio_en') as noticias_ocurrio_en,
    count(distinct n.fuente_id)                                    as fuentes_distintas,
    count(distinct f.grupo_editorial_id)                           as grupos_editoriales_distintos,
    count(distinct n.fuente_id) filter (where f.ambito in ('regional', 'comunal')) as fuentes_locales,
    (select count(*) from fuente_comunas fc where fc.comuna_id = c.id)            as fuentes_declaran_cobertura,
    min(n.fecha_publicacion)                                       as primera_publicacion,
    max(n.fecha_publicacion)                                       as ultima_publicacion
from comunas c
left join noticia_comunas nc on nc.comuna_id = c.id and not nc.rechazada
left join noticias n         on n.id = nc.noticia_id and n.estado <> 'retirada'
left join fuentes f          on f.id = n.fuente_id
group by c.id, c.nombre, c.provincia;
