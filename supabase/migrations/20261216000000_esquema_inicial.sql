-- =====================================================================
-- W.H.E.R.E — Extractor de noticias, fase 1
-- Esquema inicial. Compatible con Supabase (Postgres 15+) y Postgres puro.
--
-- Convenciones:
--   * Claves primarias UUID (gen_random_uuid()).
--   * Valores cerrados con text + CHECK (más fácil de evolucionar que ENUM).
--   * Las columnas "metodo" distinguen resultados automáticos ('reglas_v1',
--     'modelo_x') de correcciones humanas ('manual'), para poder auditar.
-- Cada bloque indica la funcionalidad (F1..F12) del documento de diseño.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Territorio
-- ---------------------------------------------------------------------
create table comunas (
    id              uuid primary key default gen_random_uuid(),
    nombre          text not null unique,
    codigo_ine      text not null unique,          -- Código Único Territorial (CUT)
    provincia       text not null,
    region          text not null default 'Metropolitana de Santiago',
    -- Variantes de escritura que también deben reconocerse ("Maipu", "PAC").
    alias           text[] not null default '{}',
    -- El nombre coincide con una palabra común u otro lugar ("Colina",
    -- "Independencia", "Recoleta", "San Pedro", "Santiago"). Se exige más
    -- contexto para asignarla y se le baja la confianza (F3).
    nombre_ambiguo  boolean not null default false
);

-- ---------------------------------------------------------------------
-- Fuentes (F1, F5, F9)
-- ---------------------------------------------------------------------
-- Dueño/conglomerado. Dos medios del mismo grupo NO cuentan como
-- corroboración independiente (F5).
create table grupos_editoriales (
    id          uuid primary key default gen_random_uuid(),
    nombre      text not null unique,
    descripcion text,
    verificado  boolean not null default false   -- ¿alguien confirmó la propiedad?
);

create table fuentes (
    id                          uuid primary key default gen_random_uuid(),
    nombre                      text not null unique,
    url_sitio                   text not null,
    grupo_editorial_id          uuid references grupos_editoriales(id),
    ambito                      text not null check (ambito in ('nacional', 'regional', 'comunal')),
    activo                      boolean not null default true,
    -- Sólo se guarda el contenido completo si el medio lo permite; si no, el
    -- resumen que entrega el propio feed (F1: "contenido o resumen permitido").
    permite_contenido_completo  boolean not null default false,
    permite_uso_imagen          boolean not null default false,
    notas                       text,
    creado_en                   timestamptz not null default now()
);

-- Un medio puede tener varios mecanismos de acceso (varios feeds, una API,
-- una página a scrapear). Cada uno es un "canal".
create table fuente_canales (
    id                  uuid primary key default gen_random_uuid(),
    fuente_id           uuid not null references fuentes(id) on delete cascade,
    metodo              text not null check (metodo in ('rss', 'api', 'scraping')),
    nombre              text not null,                     -- "Nacional", "Policial"...
    url                 text not null,
    configuracion       jsonb not null default '{}'::jsonb, -- selectores, mapeos, etc.
    activo              boolean not null default true,
    frecuencia_minutos  integer not null default 30 check (frecuencia_minutos > 0),
    ultima_ejecucion    timestamptz,
    unique (fuente_id, url)
);

-- Qué comunas declara cubrir un medio regional/comunal (F9). La cobertura
-- "observada" se calcula en las vistas a partir de las noticias reales.
create table fuente_comunas (
    fuente_id  uuid not null references fuentes(id) on delete cascade,
    comuna_id  uuid not null references comunas(id) on delete cascade,
    primary key (fuente_id, comuna_id)
);

-- ---------------------------------------------------------------------
-- Extracciones (F1, F11)
-- ---------------------------------------------------------------------
create table extracciones (
    id                  uuid primary key default gen_random_uuid(),
    fuente_id           uuid not null references fuentes(id),
    canal_id            uuid not null references fuente_canales(id),
    metodo              text not null check (metodo in ('rss', 'api', 'scraping')),
    fecha_inicio        timestamptz not null default now(),
    fecha_fin           timestamptz,
    estado              text not null default 'en_curso'
                        check (estado in ('en_curso', 'exitosa', 'parcial', 'fallida')),
    items_obtenidos     integer not null default 0,
    items_nuevos        integer not null default 0,
    items_actualizados  integer not null default 0,
    items_sin_cambios   integer not null default 0,
    items_descartados   integer not null default 0,
    error               text
);
create index on extracciones (canal_id, fecha_inicio desc);

-- ---------------------------------------------------------------------
-- Noticias = publicaciones (F1, F8, F10)
-- Una noticia es una publicación de UN medio. Varias noticias pueden
-- describir el mismo acontecimiento (ver "eventos").
-- ---------------------------------------------------------------------
create table noticias (
    id                        uuid primary key default gen_random_uuid(),
    fuente_id                 uuid not null references fuentes(id),
    extraccion_id             uuid not null references extracciones(id),  -- primera extracción
    metodo_extraccion         text not null check (metodo_extraccion in ('rss', 'api', 'scraping')),

    url_original              text not null,          -- tal como llegó
    url_canonica              text not null unique,   -- normalizada, sin parámetros de tracking

    titulo                    text not null,
    resumen                   text,
    contenido                 text,                   -- sólo si la fuente lo permite
    imagen_url                text,                   -- sólo si la fuente lo permite
    autor                     text,

    -- Temporalidad (F8). NUNCA se inventa una fecha: si no se conoce, null.
    fecha_publicacion         timestamptz,
    fecha_publicacion_origen  text not null default 'desconocida'
                              check (fecha_publicacion_origen in ('feed', 'metadatos_html', 'api', 'texto', 'desconocida')),
    fecha_actualizacion       timestamptz,            -- la que declara el medio
    fecha_extraccion          timestamptz not null default now(),
    fecha_ultima_verificacion timestamptz not null default now(),

    -- Cambios y rectificaciones (F10)
    hash_contenido            text not null,
    version_actual            integer not null default 1,
    estado                    text not null default 'activa'
                              check (estado in ('activa', 'actualizada', 'corregida', 'retirada', 'republicada')),

    -- Sentimiento (F7): describe el TONO del texto, nunca a la comuna.
    sentimiento               text check (sentimiento in ('positivo', 'negativo', 'neutral', 'mixto')),
    sentimiento_confianza     numeric(4,3) check (sentimiento_confianza between 0 and 1),
    sentimiento_metodo        text,

    -- Pendiente de clasificar/geolocalizar con la versión actual del NLP.
    procesado_en              timestamptz,
    datos_crudos              jsonb                    -- entrada original del feed/API, para auditoría
);
create index on noticias (fuente_id, fecha_publicacion desc);
create index on noticias (fecha_publicacion desc);
create index on noticias (procesado_en) where procesado_en is null;

-- Historial de versiones de cada noticia (F10). La versión 1 es la original.
create table noticia_versiones (
    id                   uuid primary key default gen_random_uuid(),
    noticia_id           uuid not null references noticias(id) on delete cascade,
    version              integer not null,
    titulo               text not null,
    resumen              text,
    contenido            text,
    hash_contenido       text not null,
    fecha_publicacion    timestamptz,
    fecha_actualizacion  timestamptz,
    detectada_en         timestamptz not null default now(),
    extraccion_id        uuid references extracciones(id),
    tipo_cambio          text not null check (tipo_cambio in ('original', 'actualizacion', 'correccion', 'retiro')),
    unique (noticia_id, version)
);

-- En qué extracción se vio cada noticia y qué pasó (trazabilidad, F11).
create table extraccion_noticias (
    extraccion_id  uuid not null references extracciones(id) on delete cascade,
    noticia_id     uuid not null references noticias(id) on delete cascade,
    resultado      text not null check (resultado in ('nueva', 'actualizada', 'sin_cambios')),
    primary key (extraccion_id, noticia_id)
);

-- ---------------------------------------------------------------------
-- Clasificación temática (F2): multi-etiqueta
-- ---------------------------------------------------------------------
create table categorias (
    id                 uuid primary key default gen_random_uuid(),
    categoria_padre_id uuid references categorias(id),
    nombre             text not null,
    slug               text not null unique,
    descripcion        text
);

create table noticia_categorias (
    noticia_id    uuid not null references noticias(id) on delete cascade,
    categoria_id  uuid not null references categorias(id),
    confianza     numeric(4,3) not null check (confianza between 0 and 1),
    metodo        text not null,              -- 'reglas_v1', 'modelo_x', 'manual'
    evidencia     text,                       -- términos que justificaron la etiqueta
    creado_en     timestamptz not null default now(),
    primary key (noticia_id, categoria_id)
);

-- ---------------------------------------------------------------------
-- Identificación geográfica (F3)
-- A nivel de publicación: lo que dice cada texto. Una misma comuna puede
-- aparecer con varias relaciones en una noticia.
-- ---------------------------------------------------------------------
create table noticia_comunas (
    noticia_id        uuid not null references noticias(id) on delete cascade,
    comuna_id         uuid not null references comunas(id),
    tipo_relacion     text not null check (tipo_relacion in ('ocurrio_en', 'mencionada', 'afectada', 'relacionada')),
    lugar_especifico  text,
    confianza         numeric(4,3) not null check (confianza between 0 and 1),
    evidencia         text not null,          -- fragmento textual que justifica la asignación
    metodo            text not null,
    creado_en         timestamptz not null default now(),
    primary key (noticia_id, comuna_id, tipo_relacion)
);

-- ---------------------------------------------------------------------
-- Acontecimientos (F4, F5, F7, F8)
-- ---------------------------------------------------------------------
create table eventos (
    id                       uuid primary key default gen_random_uuid(),
    titulo                   text not null,
    descripcion              text,
    tipo_evento              text,
    fecha_evento             date,
    fecha_evento_precision   text not null default 'desconocida'
                             check (fecha_evento_precision in ('exacta', 'aproximada', 'desconocida')),
    estado_corroboracion     text not null default 'pendiente'
                             check (estado_corroboracion in ('alta', 'limitada', 'pendiente', 'contradictoria')),
    corroboracion_detalle    jsonb,           -- cómo se calculó el estado (F11)
    -- Importancia y gravedad (F7 del doc: "importancia y gravedad")
    importancia              text check (importancia in ('alta', 'media', 'baja')),
    gravedad                 text check (gravedad in ('alta', 'media', 'baja', 'no_aplica')),
    alcance_territorial      text check (alcance_territorial in ('local', 'comunal', 'intercomunal', 'regional', 'nacional')),
    personas_afectadas       integer check (personas_afectadas >= 0),
    personas_afectadas_fuente text,           -- de dónde sale la cifra; null si no está documentada
    creado_en                timestamptz not null default now(),
    actualizado_en           timestamptz not null default now()
);
create index on eventos (fecha_evento desc);

create table evento_noticias (
    evento_id   uuid not null references eventos(id) on delete cascade,
    noticia_id  uuid not null references noticias(id) on delete cascade,
    similitud   numeric(4,3) check (similitud between 0 and 1),
    metodo      text not null,
    creado_en   timestamptz not null default now(),
    primary key (evento_id, noticia_id)
);
-- Una publicación pertenece a un solo acontecimiento.
create unique index evento_noticias_noticia_unica on evento_noticias (noticia_id);

create table evento_comunas (
    evento_id         uuid not null references eventos(id) on delete cascade,
    comuna_id         uuid not null references comunas(id),
    tipo_relacion     text not null check (tipo_relacion in ('ocurrio_en', 'mencionada', 'afectada', 'relacionada')),
    lugar_especifico  text,
    confianza         numeric(4,3) not null check (confianza between 0 and 1),
    evidencia         text,
    metodo            text not null,
    primary key (evento_id, comuna_id, tipo_relacion)
);

-- Cada elemento que suma o resta al estado de corroboración (F5).
create table corroboraciones (
    id               uuid primary key default gen_random_uuid(),
    evento_id        uuid not null references eventos(id) on delete cascade,
    fuente_id        uuid references fuentes(id),
    noticia_id       uuid references noticias(id),
    tipo             text not null check (tipo in (
                        'publicacion_independiente',  -- otro grupo editorial lo publica
                        'publicacion_mismo_grupo',     -- mismo grupo: no suma independencia
                        'misma_fuente_original',       -- todos citan el mismo comunicado
                        'antecedente_oficial',         -- documento/comunicado oficial
                        'rectificacion',
                        'contradiccion')),
    fuente_original  text,          -- "Carabineros", "Fiscalía", "Municipalidad de X"...
    coincide         boolean,       -- ¿coinciden los datos principales?
    evidencia_url    text,
    detalle          text,
    metodo           text not null,
    creado_en        timestamptz not null default now()
);
create index on corroboraciones (evento_id);

-- ---------------------------------------------------------------------
-- Revisión humana (F12)
-- Registro genérico de correcciones sobre cualquier resultado automático.
-- Sirve como conjunto de referencia para evaluar el NLP.
-- ---------------------------------------------------------------------
create table revisiones (
    id                uuid primary key default gen_random_uuid(),
    entidad           text not null check (entidad in (
                         'noticia_categorias', 'noticia_comunas', 'evento_noticias',
                         'evento_comunas', 'eventos', 'noticias', 'corroboraciones')),
    entidad_id        text not null,       -- id o clave compuesta serializada
    campo             text,
    valor_automatico  jsonb,
    valor_corregido   jsonb,
    motivo            text not null,
    responsable       text not null,       -- persona o proceso
    fecha_revision    timestamptz not null default now()
);
create index on revisiones (entidad, entidad_id);

-- ---------------------------------------------------------------------
-- Mantenimiento
-- ---------------------------------------------------------------------
create or replace function tocar_actualizado_en() returns trigger
language plpgsql as $$
begin
    new.actualizado_en := now();
    return new;
end $$;

create trigger eventos_actualizado_en
    before update on eventos
    for each row execute function tocar_actualizado_en();

-- ---------------------------------------------------------------------
-- Seguridad (Supabase): RLS activado y sin políticas => la API pública
-- (anon/authenticated) no ve nada. El extractor se conecta directo a
-- Postgres con un rol de servicio, que no está sujeto a RLS.
-- ---------------------------------------------------------------------
alter table comunas              enable row level security;
alter table grupos_editoriales   enable row level security;
alter table fuentes              enable row level security;
alter table fuente_canales       enable row level security;
alter table fuente_comunas       enable row level security;
alter table extracciones         enable row level security;
alter table noticias             enable row level security;
alter table noticia_versiones    enable row level security;
alter table extraccion_noticias  enable row level security;
alter table categorias           enable row level security;
alter table noticia_categorias   enable row level security;
alter table noticia_comunas      enable row level security;
alter table eventos              enable row level security;
alter table evento_noticias      enable row level security;
alter table evento_comunas       enable row level security;
alter table corroboraciones      enable row level security;
alter table revisiones           enable row level security;
