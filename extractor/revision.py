"""Revisión humana de resultados automáticos (F12).

Cada corrección:
  1. queda registrada en `revisiones` (resultado automático, resultado
     corregido, motivo, fecha y responsable), y
  2. se aplica con metodo = 'manual', que el NLP y la agrupación nunca pisan.
     Quitar algo se guarda como fila manual con rechazada = true, para que el
     NLP no pueda volver a agregarlo.

Las revisiones son además el conjunto de referencia para evaluar y mejorar
el NLP (se exportan en la Etapa 4).
"""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from extractor.pipeline import consolidar_evento, evaluar_evento
from extractor.repositorio import Repositorio

TIPOS_RELACION = ("ocurrio_en", "mencionada", "afectada", "relacionada")
ESTADOS_CORROBORACION = ("alta", "limitada", "pendiente", "contradictoria")


def _registrar(repo: Repositorio, entidad: str, entidad_id: str, campo: str,
               automatico: Any, corregido: Any, motivo: str, responsable: str) -> None:
    repo.cx.execute(
        """insert into revisiones (entidad, entidad_id, campo, valor_automatico, valor_corregido, motivo, responsable)
           values (%s, %s, %s, %s, %s, %s, %s)""",
        (entidad, entidad_id, campo, Jsonb(automatico), Jsonb(corregido), motivo, responsable),
    )


def _id_comuna(repo: Repositorio, nombre: str) -> str:
    fila = repo.cx.execute(
        "select id::text from comunas where lower(nombre) = lower(%s) or codigo_ine = %s", (nombre, nombre)
    ).fetchone()
    if not fila:
        raise ValueError(f"Comuna desconocida: {nombre}")
    return fila["id"]


def _reconsolidar_noticia(repo: Repositorio, noticia_id: str) -> None:
    for evento_id in repo.eventos_de_noticias([noticia_id]):
        consolidar_evento(repo, evento_id)
        evaluar_evento(repo, evento_id)


# ---------------------------------------------------------------------
def corregir_comuna(repo: Repositorio, noticia_id: str, comuna: str, tipo: str, quitar: bool,
                    motivo: str, responsable: str) -> None:
    if tipo not in TIPOS_RELACION:
        raise ValueError(f"tipo_relacion debe ser uno de {TIPOS_RELACION}")
    comuna_id = _id_comuna(repo, comuna)
    clave = (noticia_id, comuna_id, tipo)
    previo = repo.cx.execute(
        """select confianza::float, evidencia, metodo, rechazada from noticia_comunas
            where noticia_id = %s and comuna_id = %s and tipo_relacion = %s""", clave,
    ).fetchone()
    repo.cx.execute("delete from noticia_comunas where noticia_id = %s and comuna_id = %s and tipo_relacion = %s", clave)
    repo.cx.execute(
        """insert into noticia_comunas (noticia_id, comuna_id, tipo_relacion, confianza, evidencia, metodo, rechazada)
           values (%s, %s, %s, %s, %s, 'manual', %s)""",
        (*clave, 0 if quitar else 1, f"revisión humana: {motivo}", quitar),
    )
    _registrar(repo, "noticia_comunas", noticia_id, "tipo_relacion",
               {"comuna_id": comuna_id, "tipo_relacion": tipo, **(previo or {"existia": False})},
               {"comuna_id": comuna_id, "tipo_relacion": tipo, "rechazada": quitar}, motivo, responsable)
    _reconsolidar_noticia(repo, noticia_id)
    repo.commit()


def corregir_categoria(repo: Repositorio, noticia_id: str, slug: str, quitar: bool,
                       motivo: str, responsable: str) -> None:
    fila = repo.cx.execute("select id::text from categorias where slug = %s", (slug,)).fetchone()
    if not fila:
        raise ValueError(f"Categoría desconocida: {slug}")
    categoria_id = fila["id"]
    previo = repo.cx.execute(
        """select confianza::float, evidencia, metodo, rechazada from noticia_categorias
            where noticia_id = %s and categoria_id = %s""", (noticia_id, categoria_id),
    ).fetchone()
    repo.cx.execute("delete from noticia_categorias where noticia_id = %s and categoria_id = %s", (noticia_id, categoria_id))
    repo.cx.execute(
        """insert into noticia_categorias (noticia_id, categoria_id, confianza, metodo, evidencia, rechazada)
           values (%s, %s, %s, 'manual', %s, %s)""",
        (noticia_id, categoria_id, 0 if quitar else 1, f"revisión humana: {motivo}", quitar),
    )
    _registrar(repo, "noticia_categorias", noticia_id, "categoria",
               {"categoria": slug, **(previo or {"existia": False})},
               {"categoria": slug, "rechazada": quitar}, motivo, responsable)
    _reconsolidar_noticia(repo, noticia_id)
    repo.commit()


def mover_noticia(repo: Repositorio, noticia_id: str, destino: str | None, motivo: str, responsable: str) -> str:
    """Saca una publicación de su acontecimiento y la pone en `destino`
    (id de evento) o en un acontecimiento nuevo si destino es None."""
    previo = repo.cx.execute(
        "select evento_id::text, similitud::float, metodo from evento_noticias where noticia_id = %s", (noticia_id,)
    ).fetchone()
    if destino is None:
        titulo = repo.cx.execute("select titulo from noticias where id = %s", (noticia_id,)).fetchone()["titulo"]
        destino = repo.crear_evento(titulo)
    repo.cx.execute("delete from evento_noticias where noticia_id = %s", (noticia_id,))
    repo.asignar_a_evento(destino, noticia_id, None, "manual", {"revision": motivo})
    _registrar(repo, "evento_noticias", noticia_id, "evento_id", previo, {"evento_id": destino}, motivo, responsable)

    for evento_id in {destino, previo["evento_id"] if previo else None} - {None}:
        quedan = repo.cx.execute("select count(*) as n from evento_noticias where evento_id = %s", (evento_id,)).fetchone()
        if quedan["n"] == 0:
            repo.cx.execute("delete from eventos where id = %s", (evento_id,))
        else:
            consolidar_evento(repo, evento_id)
            evaluar_evento(repo, evento_id)
    repo.commit()
    return destino


def fijar_corroboracion(repo: Repositorio, evento_id: str, estado: str, motivo: str, responsable: str) -> None:
    if estado not in ESTADOS_CORROBORACION:
        raise ValueError(f"estado debe ser uno de {ESTADOS_CORROBORACION}")
    previo = repo.cx.execute(
        "select estado_corroboracion, corroboracion_detalle from eventos where id = %s", (evento_id,)
    ).fetchone()
    if not previo:
        raise ValueError(f"Acontecimiento desconocido: {evento_id}")
    repo.cx.execute(
        "update eventos set estado_corroboracion = %s, corroboracion_manual = true where id = %s", (estado, evento_id)
    )
    repo.cx.execute(
        """insert into corroboraciones (evento_id, tipo, detalle, metodo)
           values (%s, 'antecedente_oficial', %s, 'manual')""" if estado == "alta" else
        """insert into corroboraciones (evento_id, tipo, detalle, metodo, coincide)
           values (%s, 'contradiccion', %s, 'manual', false)""" if estado == "contradictoria" else
        """insert into corroboraciones (evento_id, tipo, detalle, metodo)
           values (%s, 'publicacion_independiente', %s, 'manual')""",
        (evento_id, f"revisión humana: {motivo}"),
    )
    _registrar(repo, "eventos", evento_id, "estado_corroboracion",
               {"estado": previo["estado_corroboracion"], "detalle": previo["corroboracion_detalle"]},
               {"estado": estado}, motivo, responsable)
    repo.commit()


# ---------------------------------------------------------------------
def pendientes(repo: Repositorio, limite: int = 15) -> dict[str, list[dict]]:
    """Lo que más conviene revisar primero."""
    cx = repo.cx
    return {
        "geografia_dudosa": cx.execute(
            """select nc.noticia_id::text, c.nombre as comuna, nc.tipo_relacion, nc.confianza::float,
                      left(nc.evidencia, 140) as evidencia
                 from noticia_comunas nc join comunas c on c.id = nc.comuna_id
                where nc.metodo <> 'manual' and nc.tipo_relacion = 'ocurrio_en' and nc.confianza < 0.6
                order by nc.confianza limit %s""", (limite,)).fetchall(),
        "agrupaciones_al_limite": cx.execute(
            """select en.noticia_id::text, en.evento_id::text, en.similitud::float, left(n.titulo, 90) as publicacion,
                      left(e.titulo, 90) as acontecimiento
                 from evento_noticias en join noticias n on n.id = en.noticia_id join eventos e on e.id = en.evento_id
                where en.metodo <> 'manual' and en.similitud is not null and en.similitud < 0.47
                order by en.similitud limit %s""", (limite,)).fetchall(),
        "corroboracion_a_revisar": cx.execute(
            """select id::text as evento_id, estado_corroboracion, left(titulo, 90) as titulo,
                      corroboracion_detalle -> 'razones' ->> 0 as razon
                 from eventos
                where not corroboracion_manual and (estado_corroboracion = 'contradictoria'
                      or corroboracion_detalle -> 'discrepancias' <> '{}'::jsonb)
                limit %s""", (limite,)).fetchall(),
    }
