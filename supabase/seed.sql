-- =====================================================================
-- Datos iniciales. Supabase lo ejecuta con `supabase db reset`.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Las 52 comunas de la Región Metropolitana (código CUT).
-- ⚠ Verificar códigos contra la tabla oficial SUBDERE/INE antes de producción.
-- nombre_ambiguo = el nombre es también una palabra común, un santo, otra
-- ciudad o un lugar dentro de otra comuna.
-- ---------------------------------------------------------------------
insert into comunas (codigo_ine, nombre, provincia, alias, nombre_ambiguo) values
  ('13101', 'Santiago',            'Santiago',   '{"Santiago Centro"}', true),
  ('13102', 'Cerrillos',           'Santiago',   '{}', false),
  ('13103', 'Cerro Navia',         'Santiago',   '{}', false),
  ('13104', 'Conchalí',            'Santiago',   '{}', false),
  ('13105', 'El Bosque',           'Santiago',   '{}', true),
  ('13106', 'Estación Central',    'Santiago',   '{}', false),
  ('13107', 'Huechuraba',          'Santiago',   '{}', false),
  ('13108', 'Independencia',       'Santiago',   '{}', true),
  ('13109', 'La Cisterna',         'Santiago',   '{}', true),
  ('13110', 'La Florida',          'Santiago',   '{}', true),
  ('13111', 'La Granja',           'Santiago',   '{}', true),
  ('13112', 'La Pintana',          'Santiago',   '{}', false),
  ('13113', 'La Reina',            'Santiago',   '{}', true),
  ('13114', 'Las Condes',          'Santiago',   '{}', false),
  ('13115', 'Lo Barnechea',        'Santiago',   '{}', false),
  ('13116', 'Lo Espejo',           'Santiago',   '{}', false),
  ('13117', 'Lo Prado',            'Santiago',   '{}', false),
  ('13118', 'Macul',               'Santiago',   '{}', false),
  ('13119', 'Maipú',               'Santiago',   '{}', true),
  ('13120', 'Ñuñoa',               'Santiago',   '{}', false),
  ('13121', 'Pedro Aguirre Cerda', 'Santiago',   '{"PAC"}', false),
  ('13122', 'Peñalolén',           'Santiago',   '{}', false),
  ('13123', 'Providencia',         'Santiago',   '{}', true),
  ('13124', 'Pudahuel',            'Santiago',   '{}', false),
  ('13125', 'Quilicura',           'Santiago',   '{}', false),
  ('13126', 'Quinta Normal',       'Santiago',   '{}', true),
  ('13127', 'Recoleta',            'Santiago',   '{}', true),
  ('13128', 'Renca',               'Santiago',   '{}', false),
  ('13129', 'San Joaquín',         'Santiago',   '{}', true),
  ('13130', 'San Miguel',          'Santiago',   '{}', true),
  ('13131', 'San Ramón',           'Santiago',   '{}', true),
  ('13132', 'Vitacura',            'Santiago',   '{}', false),
  ('13201', 'Puente Alto',         'Cordillera', '{}', false),
  ('13202', 'Pirque',              'Cordillera', '{}', false),
  ('13203', 'San José de Maipo',   'Cordillera', '{"Cajón del Maipo"}', false),
  ('13301', 'Colina',              'Chacabuco',  '{}', true),
  ('13302', 'Lampa',               'Chacabuco',  '{}', true),
  ('13303', 'Tiltil',              'Chacabuco',  '{"Til Til"}', false),
  ('13401', 'San Bernardo',        'Maipo',      '{}', true),
  ('13402', 'Buin',                'Maipo',      '{}', false),
  ('13403', 'Calera de Tango',     'Maipo',      '{}', false),
  ('13404', 'Paine',               'Maipo',      '{}', false),
  ('13501', 'Melipilla',           'Melipilla',  '{}', false),
  ('13502', 'Alhué',               'Melipilla',  '{}', false),
  ('13503', 'Curacaví',            'Melipilla',  '{}', false),
  ('13504', 'María Pinto',         'Melipilla',  '{}', false),
  ('13505', 'San Pedro',           'Melipilla',  '{}', true),
  ('13601', 'Talagante',           'Talagante',  '{}', false),
  ('13602', 'El Monte',            'Talagante',  '{}', true),
  ('13603', 'Isla de Maipo',       'Talagante',  '{}', false),
  ('13604', 'Padre Hurtado',       'Talagante',  '{}', false),
  ('13605', 'Peñaflor',            'Talagante',  '{}', false);

-- ---------------------------------------------------------------------
-- Categorías temáticas (F2)
-- ---------------------------------------------------------------------
insert into categorias (slug, nombre, descripcion) values
  ('seguridad',        'Seguridad y delitos', 'Robos, accidentes, procedimientos policiales, seguridad pública y prevención.'),
  ('politica',         'Política',            'Alcaldías, municipios, gobierno, decisiones públicas y elecciones.'),
  ('economia',         'Economía',            'Empleo, comercio, empresas, inflación y desarrollo económico.'),
  ('educacion',        'Educación',           'Colegios, universidades, establecimientos y políticas educativas.'),
  ('salud',            'Salud',               'Hospitales, centros de salud, campañas y acontecimientos sanitarios.'),
  ('transporte',       'Transporte',          'Metro, buses, congestión, accidentes e infraestructura vial.'),
  ('medioambiente',    'Medioambiente',       'Incendios, contaminación, clima y emergencias ambientales.'),
  ('comunidad',        'Comunidad',           'Actividades vecinales, proyectos comunales y acontecimientos sociales.'),
  ('deportes-cultura', 'Deportes y cultura',  'Actividades deportivas, espectáculos y eventos culturales.');

-- ---------------------------------------------------------------------
-- Grupos editoriales (F5). ⚠ verificado = false: la propiedad de los
-- medios cambia; hay que confirmarla antes de usarla para corroborar.
-- ---------------------------------------------------------------------
insert into grupos_editoriales (nombre, descripcion) values
  ('Televisión Nacional de Chile', 'Empresa de televisión del Estado'),
  ('Grupo Bethia',                 'Controlador de Mega'),
  ('Copesa',                       'Consorcio Periodístico de Chile'),
  ('El Mercurio S.A.P.',           'Grupo El Mercurio'),
  ('Warner Bros. Discovery',       'Controlador de CNN Chile'),
  ('Bío-Bío Comunicaciones',       null),
  ('Compañía Chilena de Comunicaciones', 'Controlador de Radio Cooperativa'),
  ('Prisa Media',                  'Controlador de ADN Radio'),
  ('Sociedad Nacional de Agricultura', 'Controlador de Radio Agricultura'),
  ('El Mostrador',                 null),
  ('The Clinic',                   null),
  ('Empresa Periodística La Nación', null);

-- ---------------------------------------------------------------------
-- Fuentes nacionales iniciales. Faltan medios regionales y comunales:
-- deben agregarse (F1, F9) con ambito = 'comunal' y sus fuente_comunas.
-- ---------------------------------------------------------------------
insert into fuentes (nombre, url_sitio, ambito, grupo_editorial_id, notas) values
  ('TVN / 24 Horas',  'https://www.24horas.cl',         'nacional', (select id from grupos_editoriales where nombre = 'Televisión Nacional de Chile'), null),
  ('Chilevisión',     'https://www.chvnoticias.cl',     'nacional', null, 'Grupo editorial por verificar'),
  ('Meganoticias',    'https://www.meganoticias.cl',    'nacional', (select id from grupos_editoriales where nombre = 'Grupo Bethia'), null),
  ('BioBioChile',     'https://www.biobiochile.cl',     'nacional', (select id from grupos_editoriales where nombre = 'Bío-Bío Comunicaciones'), null),
  ('Cooperativa',     'https://www.cooperativa.cl',     'nacional', (select id from grupos_editoriales where nombre = 'Compañía Chilena de Comunicaciones'), null),
  ('CNN Chile',       'https://www.cnnchile.com',       'nacional', (select id from grupos_editoriales where nombre = 'Warner Bros. Discovery'), null),
  ('Emol',            'https://www.emol.com',           'nacional', (select id from grupos_editoriales where nombre = 'El Mercurio S.A.P.'), null),
  ('La Tercera',      'https://www.latercera.com',      'nacional', (select id from grupos_editoriales where nombre = 'Copesa'), null),
  ('ADN Radio',       'https://www.adnradio.cl',        'nacional', (select id from grupos_editoriales where nombre = 'Prisa Media'), null),
  ('El Mostrador',    'https://www.elmostrador.cl',     'nacional', (select id from grupos_editoriales where nombre = 'El Mostrador'), null),
  ('The Clinic',      'https://www.theclinic.cl',       'nacional', (select id from grupos_editoriales where nombre = 'The Clinic'), null),
  ('La Nación',       'https://www.lanacion.cl',        'nacional', (select id from grupos_editoriales where nombre = 'Empresa Periodística La Nación'), null),
  ('Radio Agricultura','https://www.radioagricultura.cl','nacional', (select id from grupos_editoriales where nombre = 'Sociedad Nacional de Agricultura'), null);

-- Canales RSS verificados el 2026-12-16 (de los 11 feeds del proyecto
-- anterior, 7 ya no existían: 404).
insert into fuente_canales (fuente_id, metodo, nombre, url) values
  ((select id from fuentes where nombre = 'BioBioChile'),      'rss', 'General',   'https://feeds.feedburner.com/radiobiobio/NNeJ'),
  ((select id from fuentes where nombre = 'The Clinic'),       'rss', 'General',   'https://www.theclinic.cl/feed/'),
  ((select id from fuentes where nombre = 'La Nación'),        'rss', 'General',   'https://www.lanacion.cl/feed/');

-- News sitemaps que cada medio declara en su robots.txt (verificados 2026-12-16).
insert into fuente_canales (fuente_id, metodo, nombre, url, configuracion) values
  ((select id from fuentes where nombre = 'Cooperativa'),       'scraping', 'News sitemap', 'https://www.cooperativa.cl/noticias/sitemap_news.xml', '{"tipo": "news_sitemap"}'),
  ((select id from fuentes where nombre = 'El Mostrador'),      'scraping', 'News sitemap', 'https://www.elmostrador.cl/sitemap_news.xml', '{"tipo": "news_sitemap"}'),
  ((select id from fuentes where nombre = 'Meganoticias'),      'scraping', 'News sitemap', 'https://www.meganoticias.cl/sitemaps/sitemap-news.xml', '{"tipo": "news_sitemap"}'),
  ((select id from fuentes where nombre = 'CNN Chile'),         'scraping', 'News sitemap', 'https://www.cnnchile.com/_files/sitemaps/sitemap_news.xml', '{"tipo": "news_sitemap"}'),
  ((select id from fuentes where nombre = 'La Tercera'),        'scraping', 'News sitemap', 'https://www.latercera.com/arc/outboundfeeds/news-sitemap-index/?outputType=xml', '{"tipo": "news_sitemap", "max_sitemaps": 1}');

-- Sin mecanismo verificado todavía: inactivos hasta configurarlos.
insert into fuente_canales (fuente_id, metodo, nombre, url, activo, configuracion) values
  ((select id from fuentes where nombre = 'TVN / 24 Horas'), 'scraping', 'Portada', 'https://www.24horas.cl', false,
   '{"pendiente": "rss.xml da 404; robots.txt sólo declara sitemap_pags.xml"}'),
  ((select id from fuentes where nombre = 'Chilevisión'),    'scraping', 'Portada', 'https://www.chvnoticias.cl', false,
   '{"pendiente": "sin RSS ni sitemap declarado; definir selector_enlaces"}'),
  ((select id from fuentes where nombre = 'Emol'),           'scraping', 'Portada', 'https://www.emol.com', false,
   '{"pendiente": "robots.txt declara sitemapIndex.xml (no es news sitemap); revisar"}'),
  ((select id from fuentes where nombre = 'ADN Radio'),      'scraping', 'Portada', 'https://www.adnradio.cl', false,
   '{"pendiente": "feed/ da 404; sin sitemap declarado"}'),
  ((select id from fuentes where nombre = 'Radio Agricultura'), 'scraping', 'News sitemap', 'https://www.radioagricultura.cl/_files/sitemaps/sitemap_news.xml', false,
   '{"tipo": "news_sitemap", "pendiente": "robots.txt no permite leer el sitemap a agentes genéricos; pedir autorización o buscar otro mecanismo"}');
