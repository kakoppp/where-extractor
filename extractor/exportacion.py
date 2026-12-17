"""Exportación de conjuntos de datos (Etapa 4).

Genera CSV + metadata.json. El metadata incluye las ADVERTENCIAS de
cobertura (semanas insuficientes, ausencia de medios locales, grupos
editoriales sin verificar) para que nadie use los datos sin conocer sus
límites.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from extractor import __version__
from extractor.nlp import agrupacion, clasificacion, corroboracion, geografia, sentimiento

CONJUNTOS: dict[str, tuple[str, str]] = {
    "acontecimientos": ("select * from v_eventos_analitica order by fecha_evento, evento_id",
                        "Un acontecimiento por fila y comuna donde ocurrió; 'peso' reparte el hecho entre sus comunas."),
    "serie_semanal": ("select * from v_serie_semanal order by semana, comuna, categoria",
                      "Comuna x categoría x semana, con ceros explícitos y variables de cobertura. Base para ML."),
    "metricas_comuna_categoria": ("select * from v_metricas_comuna_categoria order by comuna, categoria",
                                  "Totales por comuna y categoría; acontecimientos y publicaciones por separado."),
    "calidad_informativa_comuna": ("select * from v_calidad_informativa_comuna order by comuna",
                                   "Componentes de calidad informativa por comuna, sin puntaje global."),
    "cobertura_comuna": ("select * from v_cobertura_comuna order by comuna", "Cobertura mediática por comuna."),
    "cobertura_fuente": ("select * from v_cobertura_fuente order by fuente", "Cobertura e historial por fuente."),
    "periodos_cobertura": ("select * from v_periodos_cobertura", "Semanas con y sin cobertura suficiente."),
    "publicaciones": ("""
        select n.id as noticia_id, f.nombre as fuente, f.ambito, g.nombre as grupo_editorial, n.metodo_extraccion,
               n.url_original, n.titulo, n.fecha_publicacion, n.fecha_publicacion_origen, n.fecha_extraccion,
               n.fecha_evento_estimada, n.fecha_evento_precision, n.estado, n.version_actual,
               n.sentimiento, n.fuentes_citadas, en.evento_id,
               (select string_agg(c.slug, '|') from noticia_categorias x join categorias c on c.id = x.categoria_id
                 where x.noticia_id = n.id and not x.rechazada) as categorias,
               (select string_agg(co.nombre || ':' || x.tipo_relacion, '|') from noticia_comunas x
                  join comunas co on co.id = x.comuna_id where x.noticia_id = n.id and not x.rechazada) as comunas
          from noticias n join fuentes f on f.id = n.fuente_id
          left join grupos_editoriales g on g.id = f.grupo_editorial_id
          left join evento_noticias en on en.noticia_id = n.id
         order by n.fecha_publicacion""",
                      "Trazabilidad: cada publicación con su medio, fechas, estado y acontecimiento."),
    "revisiones": ("select * from revisiones order by fecha_revision",
                   "Correcciones humanas: conjunto de referencia para evaluar el NLP."),
}


def _advertencias(cx) -> list[str]:
    calidad = cx.execute("select * from v_calidad_datos").fetchone()
    avisos = []
    if calidad["semanas_con_cobertura_suficiente"] < calidad["semanas_totales"]:
        avisos.append(
            f"Sólo {calidad['semanas_con_cobertura_suficiente']} de {calidad['semanas_totales']} semanas tienen "
            "cobertura suficiente (periodos_cobertura.csv). No presentar las demás como representativas."
        )
    if calidad["fuentes_locales"] == 0:
        avisos.append("No hay medios regionales ni comunales: la cobertura depende de medios nacionales.")
    if calidad["grupos_sin_verificar"]:
        avisos.append(f"{calidad['grupos_sin_verificar']} grupos editoriales sin verificar: la independencia "
                      "usada en la corroboración no está confirmada.")
    avisos.append("Pocas noticias sobre una comuna no significan pocos acontecimientos: revisar "
                  "fuentes_que_mencionan_comuna y calidad_informativa_comuna.")
    avisos.append("El sentimiento describe el tono de los textos; no debe usarse para calificar comunas.")
    return avisos


def exportar(cx, carpeta: Path) -> dict:
    carpeta.mkdir(parents=True, exist_ok=True)
    filas: dict[str, int] = {}
    for nombre, (consulta, _) in CONJUNTOS.items():
        destino = carpeta / f"{nombre}.csv"
        with cx.cursor() as cur, destino.open("wb") as archivo:
            archivo.write(b"\xef\xbb\xbf")  # BOM: Excel abre el CSV con tildes correctas
            with cur.copy(f"copy ({consulta}) to stdout with (format csv, header true)") as copia:
                for bloque in copia:
                    archivo.write(bloque)
        with destino.open(encoding="utf-8-sig") as archivo:
            filas[nombre] = max(sum(1 for _ in archivo) - 1, 0)

    metadata = {
        "generado_en": datetime.now(timezone.utc).isoformat(),
        "version_extractor": __version__,
        "metodos": {
            "geografia": geografia.METODO, "clasificacion": clasificacion.METODO,
            "agrupacion": agrupacion.METODO, "corroboracion": corroboracion.METODO,
            "sentimiento": sentimiento.METODO,
        },
        "conjuntos": {n: {"filas": filas[n], "descripcion": d} for n, (_, d) in CONJUNTOS.items()},
        "calidad": {k: (str(v) if v is not None and not isinstance(v, (int, float)) else v)
                    for k, v in cx.execute("select * from v_calidad_datos").fetchone().items()},
        "advertencias": _advertencias(cx),
    }
    (carpeta / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2, default=str),
                                           encoding="utf-8")
    return metadata
