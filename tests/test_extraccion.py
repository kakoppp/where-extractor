from extractor.conectores.api import mapear_items
from extractor.conectores.html_meta import extraer_metadatos, fechas_de
from extractor.conectores.rss import parsear_feed
from extractor.fechas import desde_texto
from extractor.pipeline import es_correccion
from extractor.modelos import ArticuloCrudo
from extractor.texto import hash_contenido, normalizar
from extractor.urls import canonicalizar_url

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Medio</title>
<item>
  <title><![CDATA[Robo en <b>Puente Alto</b>]]></title>
  <link>https://www.medio.cl/nacional/robo-puente-alto/?utm_source=rss</link>
  <description><![CDATA[<p>Un robo ocurri&#243; en la comuna.</p>]]></description>
  <pubDate>Tue, 15 Dec 2026 10:30:00 -0300</pubDate>
</item>
<item>
  <title>Sin fecha</title>
  <link>https://medio.cl/sin-fecha</link>
</item>
</channel></rss>"""


def test_rss_parsea_limpia_html_y_fechas():
    a, b = parsear_feed(FEED)
    assert a.titulo == "Robo en Puente Alto"
    assert a.resumen == "Un robo ocurrió en la comuna."
    assert a.fecha_publicacion.isoformat() == "2026-12-15T13:30:00+00:00"
    assert a.fecha_publicacion_origen == "feed"


def test_rss_sin_fecha_no_inventa_hoy():
    """Error del proyecto anterior: ponía la fecha de hoy. Ahora queda None."""
    _, b = parsear_feed(FEED)
    assert b.fecha_publicacion is None
    assert b.fecha_publicacion_origen == "desconocida"


def test_url_canonica():
    assert canonicalizar_url("http://www.Medio.cl/a/b/?utm_source=x&id=3#top") == "https://medio.cl/a/b?id=3"
    assert canonicalizar_url("https://medio.cl/nota/amp/") == "https://medio.cl/nota"


def test_hash_ignora_espacios_y_tildes_pero_no_cambios_reales():
    assert hash_contenido("Título  uno", "x") == hash_contenido("titulo uno", "x")
    assert hash_contenido("Título uno", "x") != hash_contenido("Título dos", "x")


def test_normalizar_conserva_largo():
    texto = "Peñalolén y Ñuñoa"
    assert len(normalizar(texto)) == len(texto)
    assert normalizar(texto) == "penalolen y nunoa"


def test_metadatos_html():
    html = """<html><head>
      <link rel="canonical" href="https://medio.cl/nota-1">
      <meta property="og:title" content="Título OG">
      <meta property="article:published_time" content="2026-12-15T10:00:00-03:00">
      <meta property="article:modified_time" content="2026-12-15T12:00:00-03:00">
    </head><body><article><p>Párrafo uno.</p><p>Párrafo dos.</p></article></body></html>"""
    meta = extraer_metadatos(html)
    publicado, modificado = fechas_de(meta)
    assert meta.url_canonica == "https://medio.cl/nota-1"
    assert meta.titulo == "Título OG"
    assert modificado > publicado
    assert meta.contenido == "Párrafo uno. Párrafo dos."


def test_fecha_sin_zona_se_interpreta_en_hora_chile():
    assert desde_texto("2026-07-01T10:00:00").utcoffset().total_seconds() == -4 * 3600


def test_api_mapea_campos():
    datos = {"data": {"items": [{"link": "https://m.cl/1", "title": "Hola", "date": "2026-12-01T10:00:00Z"}]}}
    [a] = mapear_items(datos, {"ruta_items": "data.items",
                               "campos": {"url": "link", "titulo": "title", "fecha_publicacion": "date"}})
    assert a.titulo == "Hola" and a.fecha_publicacion_origen == "api"


def test_news_sitemap_y_su_indice():
    from extractor.conectores.scraping import parsear_sitemap

    urlset = b"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
      xmlns:n="http://www.google.com/schemas/sitemap-news/0.9"><url><loc>https://m.cl/a</loc>
      <n:news><n:publication_date>2026-12-16T13:34-03:00</n:publication_date>
      <n:title><![CDATA[Capturan en Maip\xc3\xba a l\xc3\xadder de banda]]></n:title></n:news></url></urlset>"""
    indices, [a] = parsear_sitemap(urlset)
    assert indices == [] and a.titulo == "Capturan en Maipú a líder de banda"
    assert a.fecha_publicacion.isoformat() == "2026-12-16T13:34:00-03:00"

    indice = b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://m.cl/s1.xml</loc></sitemap></sitemapindex>"""
    assert parsear_sitemap(indice) == (["https://m.cl/s1.xml"], [])


def test_deteccion_de_correccion():
    assert es_correccion(ArticuloCrudo(url="x", titulo="Fe de erratas: cifra de detenidos"))
    assert not es_correccion(ArticuloCrudo(url="x", titulo="Detienen a dos personas"))
