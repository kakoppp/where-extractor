"""Conector genérico para APIs JSON de medios.

configuracion del canal (jsonb):
    ruta_items   ruta con puntos hasta la lista de artículos, p. ej. "data.articles"
    campos       mapeo campo_nuestro -> ruta en cada item, p. ej.
                 {"url": "link", "titulo": "title", "resumen": "excerpt",
                  "fecha_publicacion": "published_at", "imagen_url": "image.url"}
    parametros   parámetros fijos de la consulta (opcional)
    cabeceras    cabeceras adicionales (opcional). Las claves de API NO se
                 guardan aquí: se referencian como "env:NOMBRE_VARIABLE".
"""

import os
from typing import Any

from extractor.conectores.base import Conector
from extractor.fechas import desde_texto
from extractor.modelos import ArticuloCrudo, Canal
from extractor.texto import strip_html


def _ruta(dato: Any, ruta: str | None) -> Any:
    if not ruta:
        return dato
    for parte in ruta.split("."):
        if isinstance(dato, dict):
            dato = dato.get(parte)
        elif isinstance(dato, list) and parte.isdigit() and int(parte) < len(dato):
            dato = dato[int(parte)]
        else:
            return None
    return dato


def _resolver_secretos(cabeceras: dict[str, str]) -> dict[str, str]:
    return {
        k: os.getenv(v[4:], "") if isinstance(v, str) and v.startswith("env:") else v
        for k, v in cabeceras.items()
    }


def mapear_items(datos: Any, cfg: dict) -> list[ArticuloCrudo]:
    campos = cfg.get("campos", {})

    def campo(item, nombre):
        return _ruta(item, campos[nombre]) if campos.get(nombre) else None

    articulos = []
    for item in _ruta(datos, cfg.get("ruta_items")) or []:
        url = campo(item, "url")
        titulo = strip_html(campo(item, "titulo"))
        if not url or not titulo:
            continue
        publicado = desde_texto(campo(item, "fecha_publicacion"))
        articulos.append(
            ArticuloCrudo(
                url=url,
                titulo=titulo,
                resumen=strip_html(campo(item, "resumen")) or None,
                contenido=strip_html(campo(item, "contenido")) or None,
                imagen_url=campo(item, "imagen_url"),
                autor=campo(item, "autor"),
                fecha_publicacion=publicado,
                fecha_publicacion_origen="api" if publicado else "desconocida",
                fecha_actualizacion=desde_texto(campo(item, "fecha_actualizacion")),
                datos_crudos=item if isinstance(item, dict) else {},
            )
        )
    return articulos


class ConectorApi(Conector):
    def obtener(self, canal: Canal) -> list[ArticuloCrudo]:
        cfg = canal.configuracion
        respuesta = self.http.get(
            canal.url,
            params=cfg.get("parametros"),
            headers=_resolver_secretos(cfg.get("cabeceras", {})),
        )
        return mapear_items(respuesta.json(), cfg)
