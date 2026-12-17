"""Limpieza y normalización de texto."""

import hashlib
import re
import unicodedata

from bs4 import BeautifulSoup


def strip_html(raw_text: str | None) -> str:
    """Elimina etiquetas HTML y normaliza espacios (rescatado del proyecto anterior)."""
    soup = BeautifulSoup(raw_text or "", "html.parser")
    plain = soup.get_text(separator=" ")
    return re.sub(r"\s+", " ", plain).strip()


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, CONSERVANDO el largo del texto.

    Mantener el largo permite buscar en el texto normalizado y recortar la
    evidencia desde el texto original con las mismas posiciones.
    """
    salida = []
    for caracter in texto:
        base = unicodedata.normalize("NFD", caracter)[0]
        salida.append(base.lower() if len(base.lower()) == 1 else caracter.lower())
    return "".join(salida)


def hash_contenido(*partes: str | None) -> str:
    """Huella del contenido para detectar cambios entre extracciones."""
    unido = "\n".join(re.sub(r"\s+", " ", normalizar(p or "")).strip() for p in partes)
    return hashlib.sha256(unido.encode("utf-8")).hexdigest()


def recortar(texto: str | None, largo: int) -> str | None:
    if not texto:
        return texto
    if len(texto) <= largo:
        return texto
    corte = texto[:largo].rsplit(" ", 1)[0]
    return corte + "…"


_SUFIJO_MEDIO = re.compile(r"\s+[-|–—]\s+[A-ZÁÉÍÓÚÑ][\w.áéíóúñ]*(?:\s+[\w.áéíóúñ]+){0,2}\s*$")


def limpiar_titulo(titulo: str) -> str:
    """Quita el sufijo con el nombre del medio: 'Robo en Maipú - Meganoticias'."""
    return _SUFIJO_MEDIO.sub("", titulo).strip()


_FIN_ORACION =re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡\"«])")


def oraciones(texto: str) -> list[tuple[int, int]]:
    """Devuelve los (inicio, fin) de cada oración del texto."""
    tramos = []
    inicio = 0
    for m in _FIN_ORACION.finditer(texto):
        tramos.append((inicio, m.start()))
        inicio = m.end()
    tramos.append((inicio, len(texto)))
    return [(a, b) for a, b in tramos if b > a]
