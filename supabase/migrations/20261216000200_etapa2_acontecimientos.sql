-- =====================================================================
-- Etapa 2: identificación y agrupación de acontecimientos (F4, F8)
-- =====================================================================

-- Fecha del acontecimiento estimada en CADA publicación (F8). La del evento
-- se consolida a partir de éstas. Distinta de la fecha de publicación: una
-- noticia de hoy sobre un hecho de hace una semana no es un hecho de hoy.
alter table noticias
    add column fecha_evento_estimada  date,
    add column fecha_evento_precision text not null default 'desconocida'
        check (fecha_evento_precision in ('exacta', 'aproximada', 'desconocida')),
    add column fecha_evento_evidencia text;

-- Trazabilidad de la agrupación (F11): qué publicación del evento fue la más
-- parecida y con qué componentes se decidió.
alter table evento_noticias
    add column detalle jsonb;

alter table eventos
    add column fecha_evento_evidencia text;

-- Publicaciones procesadas por el NLP que todavía no pertenecen a un acontecimiento.
create index noticias_procesadas_idx on noticias (procesado_en) where procesado_en is not null;
