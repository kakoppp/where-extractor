"""Tono del texto (F7), versión 1 por léxico.

Distinción metodológica: el sentimiento describe el TONO de la publicación,
no el impacto real del acontecimiento ni la situación de una comuna. Por eso
se guarda por publicación y ninguna vista lo agrega por comuna.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from extractor.texto import normalizar

METODO = "lexico_v1"

POSITIVAS = [
    r"inaugur\w*", r"logr\w*", r"exito\w*", r"exitos\w*", r"benefici\w*", r"mejor(a|as|o|aron|ara)?",
    r"celebr\w*", r"gan(a|o|aron|ador\w*)", r"premi\w*", r"apoy\w*", r"solidari\w*", r"recuper\w*",
    r"rescat\w*", r"avance\w*", r"crecimiento", r"aument\w* de (empleo|cupos)", r"nuevo\w* (hospital|parque|colegio)",
    r"positiv\w*", r"histori\w* (triunfo|logro)", r"record", r"ilusion\w*", r"esperanza\w*", r"alegr\w*",
    r"reconoc\w*", r"gratuit\w*", r"acuerdo", r"reabr\w*", r"entreg\w* de (viviendas|ayuda)",
]
NEGATIVAS = [
    r"muert\w*", r"muere\w*", r"muri\w*", r"fallec\w*", r"asesin\w*", r"homicidio\w*", r"femicidio\w*",
    r"herid\w*", r"robo\w*", r"rob(aron|ado)", r"asalt\w*", r"balacera\w*", r"disparo\w*", r"violen\w*",
    r"accidente\w*", r"choque\w*", r"incendio\w*", r"emergencia\w*", r"crisis", r"caida", r"recesion",
    r"desemple\w*", r"cesant\w*", r"denunci\w*", r"conflicto\w*", r"critic\w*", r"preocupa\w*", r"alerta\w*",
    r"corte\w* de (agua|luz)", r"contaminac\w*", r"racionamiento", r"detenid\w*", r"delito\w*", r"crimen\w*",
    r"estafa\w*", r"fraude\w*", r"amenaz\w*", r"lament\w*", r"tension\w*", r"negativ\w*", r"ataque\w*",
]
_POS = re.compile(r"\b(" + "|".join(POSITIVAS) + r")\b")
_NEG = re.compile(r"\b(" + "|".join(NEGATIVAS) + r")\b")


@dataclass
class Sentimiento:
    tono: str            # positivo | negativo | neutral | mixto
    confianza: float


def analizar(titulo: str, cuerpo: str | None = None) -> Sentimiento:
    t, c = normalizar(titulo), normalizar(cuerpo or "")
    pos = 2 * len(_POS.findall(t)) + len(_POS.findall(c))
    neg = 2 * len(_NEG.findall(t)) + len(_NEG.findall(c))
    total = pos + neg
    if total < 2:
        return Sentimiento("neutral", 0.5)
    dominante = max(pos, neg) / total
    if dominante < 0.7:
        return Sentimiento("mixto", round(1 - dominante + 0.3, 3))
    tono = "positivo" if pos > neg else "negativo"
    return Sentimiento(tono, round(min(0.9, 0.4 + 0.05 * total) * dominante, 3))
