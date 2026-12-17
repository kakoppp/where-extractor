"""Fuentes originales citadas y cifras declaradas en una publicación (F5).

Sirven para responder dos preguntas del cálculo de corroboración:
  * ¿Todos los medios repiten el mismo comunicado? (misma fuente original)
  * ¿Coinciden los datos principales? (cifras de detenidos, fallecidos...)
"""

from __future__ import annotations

import re

from extractor.texto import normalizar, oraciones

# Instituciones cuya declaración constituye un antecedente oficial.
INSTITUCIONES_OFICIALES = {
    "carabineros": r"carabineros",
    "pdi": r"pdi|policia de investigaciones",
    "fiscalia": r"fiscalia|ministerio publico|fiscal\b",
    "municipalidad": r"municipalidad|municipio|alcald(e|esa|ia)",
    "senapred": r"senapred|onemi",
    "bomberos": r"bomberos",
    "minsal": r"minsal|ministerio de salud|seremi de salud",
    "gobierno": r"gobierno|ministerio|ministr[oa]|subsecretari[oa]|delegacion presidencial|delegad[oa] presidencial",
    "tribunales": r"tribunal|juzgado|corte de apelaciones|corte suprema|poder judicial",
    "servicio_medico_legal": r"servicio medico legal|sml",
    "conaf": r"conaf",
    "banco_central": r"banco central",
    "ine": r"\bine\b|instituto nacional de estadisticas",
}
# Fuentes no oficiales: cuentan como fuente original, pero no como antecedente.
OTRAS_FUENTES = {
    "testigos": r"testigos?|vecinos",
    "redes_sociales": r"redes sociales|video viral|publicacion en (x|twitter|instagram|tiktok|facebook)",
    "empresa": r"aguas andinas|enel|cge|metro de santiago|red movilidad|empresa",
}

_ATRIBUCION = re.compile(
    r"\b(segun|de acuerdo (a|con)|inform(o|aron|a)|confirm(o|aron|a)|indic(o|aron)|"
    r"precis(o|aron)|detall(o|aron)|comunicado|declaracion|reporte|parte policial|"
    r"dio a conocer|sostuvo|afirmo|explico)\b"
)

_NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
            "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12}
_CIFRA = re.compile(
    r"\b(\d{1,5}|" + "|".join(_NUMEROS) + r")\s+(?:\w+\s+){0,2}?"
    r"(detenid|fallecid|muert|herid|lesionad|evacuad|damnificad|victimas?)\w*"
)
_CLAVE_CIFRA = {"detenid": "detenidos", "fallecid": "fallecidos", "muert": "fallecidos", "herid": "heridos",
                "lesionad": "heridos", "evacuad": "evacuados", "damnificad": "damnificados",
                "victima": "victimas", "victimas": "victimas"}

_DESMENTIDO = re.compile(
    r"\b(desmient\w*|desmintio|desmentid\w*|es falso|informacion falsa|noticia falsa|fake news|"
    r"no es efectivo que|no corresponde a la realidad)\b"
)


def fuentes_citadas(texto: str) -> list[str]:
    """Instituciones o fuentes citadas con un verbo de atribución en la
    misma oración ("según informó Carabineros", "la PDI confirmó...")."""
    citadas: list[str] = []
    for a, b in oraciones(texto):
        oracion = normalizar(texto[a:b])
        if not _ATRIBUCION.search(oracion):
            continue
        for nombre, patron in {**INSTITUCIONES_OFICIALES, **OTRAS_FUENTES}.items():
            if nombre not in citadas and re.search(r"\b(" + patron + r")\b", oracion):
                citadas.append(nombre)
    return citadas


def es_oficial(fuente: str) -> bool:
    return fuente in INSTITUCIONES_OFICIALES


def cifras(texto: str) -> dict[str, int]:
    """{"detenidos": 2, "fallecidos": 1}. Si una cifra aparece varias veces,
    se guarda la mayor."""
    resultado: dict[str, int] = {}
    for m in _CIFRA.finditer(normalizar(texto)):
        valor = m.group(1)
        numero = int(valor) if valor.isdigit() else _NUMEROS[valor]
        clave = _CLAVE_CIFRA[m.group(2)]
        resultado[clave] = max(numero, resultado.get(clave, 0))
    return resultado


def tiene_desmentido(texto: str) -> bool:
    return bool(_DESMENTIDO.search(normalizar(texto)))
