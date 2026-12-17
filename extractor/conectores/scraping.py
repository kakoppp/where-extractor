"""Conector de web scraping para medios sin RSS ni API. Dos modos:

1) tipo = "news_sitemap"  (preferido cuando existe)
   Lee el sitemap de noticias que el propio medio publica para buscadores
   (declarado en su robots.txt). Trae URL, título y fecha de publicación
   estructurados, sin tener que interpretar el HTML de la portada.
       max_articulos   máximo por ejecución (por defecto 50)
       max_sitemaps    si la URL es un índice, cuántos sub-sitemaps leer (por defecto 1)

2) tipo = "portada"  (por defecto)
   Recorre los enlaces de una página y lee cada noticia.
       selector_enlaces  selector CSS de los enlaces (obligatorio)
       patron_url        regex que deben cumplir las URLs (opcional)
       max_articulos     máximo por ejecución (por defecto 30)
"""

import logging
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from extractor.conectores.base import Conector
from extractor.conectores.html_meta import extraer_metadatos, fechas_de
from extractor.fechas import desde_texto
from extractor.http import ErrorHttp
from extractor.modelos import ArticuloCrudo, Canal
from extractor.texto import strip_html

log = logging.getLogger(__name__)


def _local(tag: str) -> str:
    """'{http://...sitemap-news/0.9}title' -> 'title' (ignora prefijos de namespace)."""
    return tag.rsplit("}", 1)[-1]


def _hijo(elemento: ET.Element, nombre: str) -> ET.Element | None:
    for e in elemento.iter():
        if e is not elemento and _local(e.tag) == nombre:
            return e
    return None


def parsear_sitemap(contenido: bytes) -> tuple[list[str], list[ArticuloCrudo]]:
    """Devuelve (sub-sitemaps, artículos). Un índice sólo trae sub-sitemaps."""
    raiz = ET.fromstring(contenido)
    if _local(raiz.tag) == "sitemapindex":
        return [(_hijo(s, "loc").text or "").strip() for s in raiz if _hijo(s, "loc") is not None], []

    articulos = []
    for url in raiz:
        loc = _hijo(url, "loc")
        news = _hijo(url, "news")
        if loc is None or news is None:
            continue
        titulo_e = _hijo(news, "title")
        fecha_e = _hijo(news, "publication_date")
        claves_e = _hijo(news, "keywords")
        titulo = strip_html(titulo_e.text if titulo_e is not None else "")
        if not titulo:
            continue
        fecha_txt = fecha_e.text.strip() if fecha_e is not None and fecha_e.text else None
        publicado = desde_texto(fecha_txt)
        articulos.append(
            ArticuloCrudo(
                url=loc.text.strip(),
                titulo=titulo,
                fecha_publicacion=publicado,
                fecha_publicacion_origen="metadatos_html" if publicado else "desconocida",
                datos_crudos={
                    "sitemap_fecha": fecha_txt,
                    "keywords": claves_e.text if claves_e is not None else None,
                },
            )
        )
    return [], articulos


class ConectorScraping(Conector):
    def obtener(self, canal: Canal) -> list[ArticuloCrudo]:
        if canal.configuracion.get("tipo") == "news_sitemap":
            return self._news_sitemap(canal)
        return self._portada(canal)

    def _news_sitemap(self, canal: Canal) -> list[ArticuloCrudo]:
        cfg = canal.configuracion
        if not self.http.permitido(canal.url):
            raise PermissionError(f"robots.txt no permite leer {canal.url}")
        indices, articulos = parsear_sitemap(self.http.get(canal.url).content)
        for sub in indices[: int(cfg.get("max_sitemaps", 1))]:
            articulos += parsear_sitemap(self.http.get(sub).content)[1]
        # Lo más reciente primero; las sin fecha al final.
        articulos.sort(key=lambda a: a.fecha_publicacion.timestamp() if a.fecha_publicacion else 0, reverse=True)
        return articulos[: int(cfg.get("max_articulos", 50))]

    def _portada(self, canal: Canal) -> list[ArticuloCrudo]:
        cfg = canal.configuracion
        selector = cfg.get("selector_enlaces")
        if not selector:
            raise ValueError(f"Canal {canal.nombre} sin 'selector_enlaces' en configuracion")
        if not self.http.permitido(canal.url):
            raise PermissionError(f"robots.txt no permite leer {canal.url}")

        portada = BeautifulSoup(self.http.get(canal.url).text, "html.parser")
        patron = re.compile(cfg["patron_url"]) if cfg.get("patron_url") else None

        enlaces: list[str] = []
        for a in portada.select(selector):
            href = a.get("href")
            if not href:
                continue
            url = urljoin(canal.url, href)
            if patron and not patron.search(url):
                continue
            if url not in enlaces:
                enlaces.append(url)

        articulos = []
        for url in enlaces[: int(cfg.get("max_articulos", 30))]:
            if not self.http.permitido(url):
                log.info("robots.txt excluye %s", url)
                continue
            try:
                meta = extraer_metadatos(self.http.get(url).text)
            except ErrorHttp as e:
                log.warning("No se pudo leer %s: %s", url, e)
                continue
            if not meta.titulo:
                continue
            publicado, modificado = fechas_de(meta)
            articulos.append(
                ArticuloCrudo(
                    url=url,
                    titulo=meta.titulo,
                    resumen=meta.descripcion,
                    contenido=meta.contenido,
                    imagen_url=meta.imagen_url,
                    autor=meta.autor,
                    fecha_publicacion=publicado,
                    fecha_publicacion_origen="metadatos_html" if publicado else "desconocida",
                    fecha_actualizacion=modificado,
                    url_canonica_declarada=meta.url_canonica,
                    datos_crudos={"publicado": meta.publicado, "modificado": meta.modificado},
                )
            )
        return articulos
