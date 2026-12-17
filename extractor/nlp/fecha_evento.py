"""Estimación de la fecha del acontecimiento (F8), versión 1 por reglas.

Separa "cuándo ocurrió" de "cuándo se publicó" e indica la precisión:

    exacta       fecha explícita ("el 12 de diciembre"), "hoy", "ayer",
                 o un día de la semana pasado ("el pasado sábado")
    aproximada   "anoche", "la semana pasada", o — sin ninguna expresión
                 temporal — la fecha de publicación como mejor estimación
    desconocida  sin expresión temporal y sin fecha de publicación

Las expresiones relativas se resuelven contra la fecha de publicación en
hora de Chile.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from extractor.fechas import ZONA_CHILE
from extractor.texto import normalizar

MESES = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
     "septiembre", "octubre", "noviembre", "diciembre"], start=1)}
MESES["setiembre"] = 9
DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}

_FECHA_EXPLICITA = re.compile(
    r"\b(?:(lunes|martes|miercoles|jueves|viernes|sabado|domingo) )?(\d{1,2}) de ("
    + "|".join(MESES) + r")(?: de(?:l)? (\d{4}))?\b"
)
_DIA_PASADO = re.compile(r"\b(?:el|este) pasado (lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b"
                         r"|\bel (lunes|martes|miercoles|jueves|viernes|sabado|domingo) pasado\b")
_RELATIVAS = [
    (re.compile(r"\b(hoy|esta manana|esta madrugada|esta tarde|durante la jornada de hoy)\b"), 0, "exacta"),
    (re.compile(r"\bayer\b"), -1, "exacta"),
    (re.compile(r"\banteayer\b"), -2, "exacta"),
    (re.compile(r"\b(anoche|la noche del (domingo|lunes|martes|miercoles|jueves|viernes|sabado))\b"), -1, "aproximada"),
    (re.compile(r"\bla semana pasada\b"), -7, "aproximada"),
]


@dataclass
class FechaEvento:
    fecha: date | None
    precision: str          # exacta | aproximada | desconocida
    evidencia: str


def _dia_publicacion(publicado: datetime | None) -> date | None:
    if publicado is None:
        return None
    return publicado.astimezone(ZONA_CHILE).date() if publicado.tzinfo else publicado.date()


def _fecha_explicita(m: re.Match, referencia: date | None) -> date | None:
    dia, mes = int(m.group(2)), MESES[m.group(3)]
    if m.group(4):
        anio = int(m.group(4))
    elif referencia:
        anio = referencia.year
    else:
        return None
    try:
        fecha = date(anio, mes, dia)
    except ValueError:
        return None
    if not m.group(4) and referencia:
        # "el 28 de diciembre" en una nota de enero -> año anterior;
        # "el 12 de enero" en una nota de diciembre -> año siguiente.
        if fecha > referencia + timedelta(days=180):
            fecha = fecha.replace(year=anio - 1)
        elif fecha < referencia - timedelta(days=180):
            fecha = fecha.replace(year=anio + 1)
    elif m.group(4) and referencia and abs((fecha - referencia).days) > MAX_DIAS_FECHA_CON_ANIO:
        return None   # "18 de julio del 2022": contexto histórico, no el hecho
    return fecha


MAX_DIAS_FECHA_CON_ANIO = 60
ORACIONES_LEAD = 2


def _lead(texto: str) -> str:
    """Título + primeras oraciones: donde el periodismo responde '¿cuándo?'."""
    from extractor.texto import oraciones
    tramos = oraciones(texto)
    fin = tramos[min(ORACIONES_LEAD, len(tramos) - 1)][1] if tramos else len(texto)
    return texto[:fin]


def estimar(texto: str, publicado: datetime | None) -> FechaEvento:
    """texto: título + '. ' + cuerpo."""
    norm = normalizar(texto)
    ref = _dia_publicacion(publicado)

    lead = len(_lead(texto))
    for m in _FECHA_EXPLICITA.finditer(norm[:lead]):
        fecha = _fecha_explicita(m, ref)
        if fecha:
            return FechaEvento(fecha, "exacta", texto[m.start():m.end()])

    if ref:
        m = _DIA_PASADO.search(norm)
        if m:
            objetivo = DIAS[m.group(1) or m.group(2)]
            retroceso = (ref.weekday() - objetivo) % 7 or 7
            return FechaEvento(ref - timedelta(days=retroceso), "exacta", texto[m.start():m.end()])

        for patron, delta, precision in _RELATIVAS:
            m = patron.search(norm)
            if m:
                return FechaEvento(ref + timedelta(days=delta), precision, texto[m.start():m.end()])

        return FechaEvento(ref, "aproximada", "sin expresión temporal: se usa la fecha de publicación")

    return FechaEvento(None, "desconocida", "sin expresión temporal ni fecha de publicación")
