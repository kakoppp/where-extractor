"""Importancia, gravedad y alcance de un acontecimiento (punto 7 del diseño).

Regla central: la CANTIDAD DE PUBLICACIONES NO se usa. Un corte de agua que
publicó un solo medio puede ser más importante que un espectáculo que
publicaron diez.

Componentes (cada uno queda en importancia_detalle):
  gravedad             alta / media / baja / no_aplica, por el tipo de daño
  personas_afectadas   sólo si una cifra está documentada en el texto
  alcance_territorial  local / comunal / intercomunal / regional / nacional
  servicios_basicos    corte de agua, luz, gas, transporte suspendido
  relevancia_publica   temas de interés colectivo con alcance comunal o mayor

importancia: alta (≥3 puntos), media (1-2), baja (0).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from extractor.texto import normalizar

_GRAVEDAD_ALTA = re.compile(
    r"\b(muert\w*|muere\w*|muri\w*|fallec\w*|homicidio\w*|femicidio\w*|asesin\w*|incendio\w* forestal\w*|"
    r"emergencia\w*|evacuad\w*|evacuacion\w*|derrumbe\w*|aluvion\w*|herid\w* de gravedad|grave\w*|"
    r"secuestr\w*|balacera\w*|alerta roja)\b"
)
_GRAVEDAD_MEDIA = re.compile(
    r"\b(herid\w*|lesionad\w*|robo\w* con violencia|asalt\w*|portonazo\w*|encerrona\w*|incendio\w*|"
    r"accidente\w*|choque\w*|atropell\w*|corte\w* de (agua|luz|suministro|energia)|alerta amarilla|"
    r"contaminac\w*|inundac\w*)\b"
)
_GRAVEDAD_BAJA = re.compile(r"\b(robo\w*|hurto\w*|detenid\w*|daño\w*|denuncia\w*|congestion|desvio\w*)\b")
_SERVICIOS = re.compile(
    r"\b(corte\w* de (agua|luz|suministro|energia|gas)|sin (agua|luz|suministro)|racionamiento|"
    r"suspension del servicio|servicio suspendido|cierre de (estacion\w*|linea\w*)|metro suspend\w*)\b"
)
_NACIONAL = re.compile(r"\b(todo el pais|a nivel nacional|en todo chile|nacional)\b")
_PERSONAS = re.compile(
    r"\b(\d{1,3}(?:\.\d{3})*|\d+)\s+(?:mil\s+)?(personas|familias|hogares|clientes|vecinos|habitantes|"
    r"usuarios|viviendas|evacuados|damnificados|afectados|pacientes|estudiantes)\b"
)
_TEMAS_PUBLICOS = {"salud", "educacion", "transporte", "medioambiente", "comunidad", "seguridad"}


@dataclass
class Evaluacion:
    importancia: str
    gravedad: str
    alcance_territorial: str | None
    personas_afectadas: int | None
    personas_afectadas_fuente: str | None
    detalle: dict


def _personas(texto: str, norm: str) -> tuple[int | None, str | None]:
    mejor: tuple[int, str] | None = None
    for m in _PERSONAS.finditer(norm):
        numero = int(m.group(1).replace(".", ""))
        if "mil" in m.group(0).split():
            numero *= 1000
        if mejor is None or numero > mejor[0]:
            inicio = max(0, m.start() - 60)
            mejor = (numero, f"texto: «…{texto[inicio:m.end()].strip()}»")
    return mejor if mejor else (None, None)


def evaluar(texto: str, categorias: set[str], comunas_afectadas: int, tiene_lugar_especifico: bool) -> Evaluacion:
    """texto: títulos y cuerpos de las publicaciones del acontecimiento.
    comunas_afectadas: comunas con relación ocurrio_en o afectada."""
    norm = normalizar(texto)

    if _GRAVEDAD_ALTA.search(norm):
        gravedad = "alta"
    elif _GRAVEDAD_MEDIA.search(norm):
        gravedad = "media"
    elif _GRAVEDAD_BAJA.search(norm) and categorias & {"seguridad", "medioambiente", "transporte", "salud"}:
        gravedad = "baja"
    else:
        gravedad = "no_aplica"

    if _NACIONAL.search(norm) and comunas_afectadas == 0:
        alcance = "nacional"
    elif comunas_afectadas >= 4:
        alcance = "regional"
    elif comunas_afectadas >= 2:
        alcance = "intercomunal"
    elif comunas_afectadas == 1:
        alcance = "local" if tiene_lugar_especifico else "comunal"
    else:
        alcance = None

    personas, fuente_personas = _personas(texto, norm)
    servicios = bool(_SERVICIOS.search(norm))

    puntos = {"gravedad": {"alta": 2, "media": 1}.get(gravedad, 0)}
    puntos["personas"] = 2 if personas and personas >= 100 else (1 if personas and personas >= 10 else 0)
    puntos["alcance"] = 1 if alcance in ("intercomunal", "regional", "nacional") else 0
    puntos["servicios_basicos"] = 2 if servicios else 0
    puntos["relevancia_publica"] = 1 if (categorias & _TEMAS_PUBLICOS and alcance and alcance != "nacional") else 0
    total = sum(puntos.values())
    importancia = "alta" if total >= 3 else ("media" if total >= 1 else "baja")

    return Evaluacion(
        importancia=importancia,
        gravedad=gravedad,
        alcance_territorial=alcance,
        personas_afectadas=personas,
        personas_afectadas_fuente=fuente_personas,
        detalle={"puntos": puntos, "total": total, "servicios_basicos": servicios,
                 "nota": "la cantidad de publicaciones no se usa para la importancia"},
    )
