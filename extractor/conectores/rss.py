"""Conector RSS/Atom."""

import feedparser

from extractor.conectores.base import Conector
from extractor.fechas import desde_struct_time
from extractor.modelos import ArticuloCrudo, Canal
from extractor.texto import strip_html


def _imagen(entry) -> str | None:
    for clave in ("media_content", "media_thumbnail"):
        for media in entry.get(clave) or []:
            if media.get("url"):
                return media["url"]
    for enlace in entry.get("links") or []:
        if enlace.get("rel") == "enclosure" and str(enlace.get("type", "")).startswith("image"):
            return enlace.get("href")
    return None


def parsear_feed(contenido: bytes | str) -> list[ArticuloCrudo]:
    feed = feedparser.parse(contenido)
    articulos = []
    for entry in feed.entries:
        url = entry.get("link")
        titulo = strip_html(entry.get("title"))
        if not url or not titulo:
            continue

        contenido_html = None
        if entry.get("content"):
            contenido_html = entry["content"][0].get("value")

        publicado = desde_struct_time(entry.get("published_parsed"))
        actualizado = desde_struct_time(entry.get("updated_parsed"))
        if actualizado and publicado and actualizado <= publicado:
            actualizado = None

        articulos.append(
            ArticuloCrudo(
                url=url,
                titulo=titulo,
                resumen=strip_html(entry.get("summary")) or None,
                contenido=strip_html(contenido_html) or None,
                imagen_url=_imagen(entry),
                autor=entry.get("author"),
                fecha_publicacion=publicado,
                fecha_publicacion_origen="feed" if publicado else "desconocida",
                fecha_actualizacion=actualizado,
                datos_crudos={
                    "id": entry.get("id"),
                    "link": url,
                    "title": entry.get("title"),
                    "published": entry.get("published"),
                    "updated": entry.get("updated"),
                    "tags": [t.get("term") for t in entry.get("tags") or []],
                },
            )
        )
    return articulos


class ConectorRss(Conector):
    def obtener(self, canal: Canal) -> list[ArticuloCrudo]:
        respuesta = self.http.get(canal.url)
        return parsear_feed(respuesta.content)
