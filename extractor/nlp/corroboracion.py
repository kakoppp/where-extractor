"""Estado de corroboración de un acontecimiento (F5), versión 1.

Evalúa los seis criterios del documento de diseño:
  1. cuántos medios publicaron el acontecimiento
  2. si son editorialmente independientes (grupos editoriales distintos)
  3. si usan la misma fuente original (todos citan el mismo comunicado)
  4. si existen antecedentes oficiales (declaración atribuida a una institución)
  5. si las versiones coinciden en los datos principales (cifras)
  6. si hubo rectificaciones o retiros

Estados (nunca se califica algo de "falso" por aparecer en un medio):
  contradictoria  un medio desmiente la información o una publicación fue retirada
  alta            ≥2 grupos editoriales independientes, cifras coincidentes y
                  respaldo: antecedente oficial o ≥2 fuentes originales distintas
  limitada        hay información publicada, pero sin el respaldo anterior
  pendiente       un solo grupo editorial y sin antecedente oficial, o con
                  cifras discrepantes que requieren revisión humana

Cantidad de publicaciones ≠ veracidad: diez notas del mismo grupo cuentan
como UN medio independiente.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from extractor.nlp.citas import es_oficial

METODO = "corroboracion_v1"


@dataclass
class Miembro:
    noticia_id: str
    fuente_id: str
    grupo_id: str | None            # None => independencia desconocida: se trata como grupo propio
    grupo_verificado: bool
    fuentes_citadas: list[str] = field(default_factory=list)
    cifras: dict[str, int] = field(default_factory=dict)
    estado: str = "activa"
    desmiente: bool = False


@dataclass
class Resultado:
    estado: str
    detalle: dict
    filas: list[dict]               # filas para la tabla corroboraciones


def evaluar(miembros: list[Miembro]) -> Resultado:
    vigentes = [m for m in miembros if m.estado != "retirada"]
    filas: list[dict] = []

    # 1-2. Medios y grupos editoriales independientes
    grupos_vistos: set[str] = set()
    for m in vigentes:
        grupo = m.grupo_id or f"fuente:{m.fuente_id}"
        tipo = "publicacion_mismo_grupo" if grupo in grupos_vistos else "publicacion_independiente"
        grupos_vistos.add(grupo)
        filas.append({"tipo": tipo, "fuente_id": m.fuente_id, "noticia_id": m.noticia_id,
                      "detalle": None if m.grupo_id else "grupo editorial desconocido"})
    grupos = len(grupos_vistos)
    medios = len({m.fuente_id for m in vigentes})
    sin_verificar = any(not m.grupo_verificado for m in vigentes)

    # 3-4. Fuentes originales y antecedentes oficiales
    originales = {f for m in vigentes for f in m.fuentes_citadas}
    oficiales = sorted(f for f in originales if es_oficial(f))
    for f in oficiales:
        quien = next(m for m in vigentes if f in m.fuentes_citadas)
        filas.append({"tipo": "antecedente_oficial", "fuente_id": quien.fuente_id, "noticia_id": quien.noticia_id,
                      "fuente_original": f, "detalle": "declaración atribuida a la institución"})
    con_cita = [m for m in vigentes if m.fuentes_citadas]
    misma_fuente = (len(con_cita) >= 2 and len(originales) == 1)
    if misma_fuente:
        filas.append({"tipo": "misma_fuente_original", "fuente_original": next(iter(originales)),
                      "detalle": f"{len(con_cita)} publicaciones citan sólo esta fuente"})

    # 5. Coincidencia de cifras entre grupos distintos
    discrepancias: dict[str, list[int]] = {}
    for clave in {k for m in vigentes for k in m.cifras}:
        valores = sorted({m.cifras[clave] for m in vigentes if clave in m.cifras})
        if len(valores) > 1:
            discrepancias[clave] = valores
    for clave, valores in discrepancias.items():
        filas.append({"tipo": "contradiccion", "coincide": False,
                      "detalle": f"cifras distintas de {clave}: {valores} (puede ser una actualización)"})

    # 6. Rectificaciones, retiros y desmentidos
    for m in miembros:
        if m.estado == "corregida":
            filas.append({"tipo": "rectificacion", "fuente_id": m.fuente_id, "noticia_id": m.noticia_id,
                          "detalle": "el medio corrigió la publicación"})
        if m.estado == "retirada":
            filas.append({"tipo": "contradiccion", "fuente_id": m.fuente_id, "noticia_id": m.noticia_id,
                          "coincide": False, "detalle": "publicación retirada por el medio"})
        if m.desmiente and len(vigentes) >= 2:
            filas.append({"tipo": "contradiccion", "fuente_id": m.fuente_id, "noticia_id": m.noticia_id,
                          "coincide": False, "detalle": "la publicación contiene un desmentido"})

    # Decisión
    respaldo = bool(oficiales) or (len(originales) >= 2 and not misma_fuente)
    # Un desmentido sólo es contradicción si hay versiones que chocan: al menos
    # dos publicaciones y no todas desmienten. Una nota única que INFORMA sobre
    # un desmentido ("el sindicato desmintió...") es el hecho mismo, no un choque.
    choque = len(vigentes) >= 2 and any(m.desmiente for m in vigentes) and not all(m.desmiente for m in vigentes)
    razones: list[str] = []
    if any(m.estado == "retirada" for m in miembros) or choque:
        estado = "contradictoria"
        razones.append("hay un desmentido o una publicación retirada")
    elif discrepancias:
        estado = "pendiente"
        razones.append("las cifras no coinciden entre publicaciones: requiere revisión")
    elif grupos >= 2 and respaldo:
        estado = "alta"
        razones.append(f"{grupos} grupos editoriales independientes con respaldo "
                       + ("oficial" if oficiales else "de fuentes originales distintas"))
    elif grupos == 1 and not oficiales:
        estado = "pendiente"
        razones.append("un solo grupo editorial y sin antecedente oficial")
    else:
        estado = "limitada"
        razones.append("hay información publicada, pero sin respaldo independiente suficiente"
                       if grupos >= 2 else "un solo grupo editorial, con antecedente oficial citado")

    detalle = {
        "metodo": METODO,
        "publicaciones": len(vigentes),
        "medios": medios,
        "grupos_independientes": grupos,
        "independencia_sin_verificar": sin_verificar,
        "fuentes_originales": sorted(originales),
        "antecedentes_oficiales": oficiales,
        "misma_fuente_original": misma_fuente,
        "discrepancias": discrepancias,
        "rectificaciones": sum(m.estado == "corregida" for m in miembros),
        "retiradas": sum(m.estado == "retirada" for m in miembros),
        "razones": razones,
    }
    return Resultado(estado, detalle, filas)
