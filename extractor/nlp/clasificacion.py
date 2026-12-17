"""Clasificación temática multi-etiqueta por reglas (F2), versión 1.

Una noticia puede quedar en varias categorías: no se fuerza una sola.
Cada término encontrado suma 1 punto (2 si está en el título). Una
categoría se asigna con 2 puntos o más. La evidencia guarda los términos
encontrados para poder auditar y corregir la clasificación.

Es una línea base: las correcciones humanas (tabla revisiones) servirán
para entrenar y evaluar un modelo que la reemplace.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from extractor.texto import normalizar

METODO = "reglas_v1"
UMBRAL = 2

# Patrones sobre texto normalizado (minúsculas, sin tildes).
TERMINOS: dict[str, list[str]] = {
    "seguridad": [
        r"rob(o|os|aron|ada|ado|ados)", r"asalt\w*", r"hurto\w*", r"delincuen\w*", r"detenid[oa]s?",
        r"carabineros", r"pdi", r"fiscalia", r"homicidio\w*", r"balacera\w*", r"balead[oa]s?", r"disparo\w*",
        r"portonazo\w*", r"encerrona\w*", r"turbazo\w*", r"narco\w*", r"droga\w*", r"incautac\w*",
        r"imputad[oa]s?", r"formaliz\w*", r"femicidio\w*", r"violencia intrafamiliar", r"secuestr\w*",
        r"extorsion\w*", r"estafa\w*", r"delito\w*", r"crimen\w*", r"asesinat\w*", r"apunal\w*",
        r"seguridad publica", r"prevencion del delito", r"operativo policial", r"allanamiento\w*",
        r"armas? de fuego", r"accidente\w*",
    ],
    "politica": [
        r"alcalde\w*", r"alcaldesa", r"municipalidad\w*", r"municipio\w*", r"municipal\w*", r"concejo municipal",
        r"concejal\w*", r"gobierno", r"ministr[oa]s?", r"ministerio", r"president[ea]", r"diputad[oa]s?",
        r"senador\w*", r"congreso", r"eleccion\w*", r"electoral\w*", r"candidat[oa]s?", r"votacion\w*",
        r"plebiscito", r"gobernador\w*", r"delegad[oa] presidencial", r"servel", r"proyecto de ley",
        r"partidos? politicos?", r"decreto\w*", r"seremi\w*",
    ],
    "economia": [
        r"emple[oa]\w*", r"desemple\w*", r"cesantia", r"comercio", r"comerciante\w*", r"empresa\w*",
        r"inflacion", r"ipc", r"precios?", r"sueldo\w*", r"salario\w*", r"economi\w*", r"inversion\w*",
        r"banco central", r"pymes?", r"exportac\w*", r"ventas", r"retail", r"impuesto\w*", r"tributari\w*",
        r"mercado laboral", r"emprendedor\w*", r"emprendimiento\w*",
    ],
    "educacion": [
        r"colegios?", r"liceos?", r"escuelas?", r"universidad\w*", r"estudiante\w*", r"alumn[oa]s?",
        r"profesor\w*", r"docente\w*", r"educaci\w*", r"mineduc", r"matricula\w*", r"paes", r"simce",
        r"jardin(es)? infantil\w*", r"junji", r"establecimiento\w* educacional\w*", r"slep",
    ],
    "salud": [
        r"hospital\w*", r"cesfam", r"consultorio\w*", r"clinica\w*", r"salud", r"minsal", r"vacun\w*",
        r"pacientes?", r"medic[oa]s?", r"enfermedad\w*", r"virus", r"brote\w*", r"epidemi\w*",
        r"servicio de urgencia", r"sapu", r"sar", r"fonasa", r"isapre\w*", r"campana de invierno",
        r"influenza", r"dengue", r"cirugia\w*", r"lista de espera",
    ],
    "transporte": [
        r"metro", r"linea \d+", r"bus(es)?", r"micros?", r"red movilidad", r"transporte\w*",
        r"congestion", r"tacos?", r"autopista\w*", r"transito", r"vial(es)?", r"carretera\w*",
        r"choque\w*", r"colision\w*", r"atropell\w*", r"ciclovia\w*", r"efe", r"trenes?",
        r"aeropuerto", r"conductor\w*", r"licencia de conducir", r"desvio\w*",
    ],
    "medioambiente": [
        r"incendio\w* forestal\w*", r"incendio\w*", r"contaminacion", r"contaminante\w*",
        r"calidad del aire", r"preemergencia\w*", r"alerta ambiental", r"smog", r"climatic\w*",
        r"lluvia\w*", r"sistema frontal", r"ola de calor", r"temperatura\w*", r"sequia",
        r"emergencia ambiental", r"reciclaje", r"residuos", r"microbasural\w*", r"vertedero\w*",
        r"areas? verdes?", r"humedal\w*", r"conaf", r"senapred", r"inundac\w*", r"aluvion\w*",
        r"sismo\w*", r"temblor\w*", r"corte\w* de agua",
    ],
    "comunidad": [
        r"vecin[oa]s?", r"juntas? de vecinos", r"comunidad\w*", r"comunitari\w*", r"barrio\w*",
        r"proyecto\w* comunal\w*", r"operativo social", r"adultos? mayor(es)?", r"campamento\w*",
        r"vivienda\w*", r"subsidio\w*", r"plazas?", r"sede social", r"voluntari\w*", r"solidari\w*",
        r"organizaciones sociales", r"actividad\w* comunal\w*", r"fiesta\w* costumbrista\w*",
    ],
    "deportes-cultura": [
        r"futbol\w*", r"partido\w*", r"campeonato\w*", r"torneo\w*", r"deport\w*", r"estadio\w*",
        r"concierto\w*", r"festival\w*", r"teatro\w*", r"musica\w*", r"museo\w*", r"exposicion\w*",
        r"cultura\w*", r"cultural\w*", r"artista\w*", r"cine", r"pelicula\w*", r"espectaculo\w*",
        r"biblioteca\w*", r"feria del libro", r"maraton\w*", r"olimpi\w*",
    ],
}


@dataclass
class Etiqueta:
    categoria_id: str
    slug: str
    confianza: float
    evidencia: str

    def como_fila(self) -> dict:
        return {"categoria_id": self.categoria_id, "confianza": round(self.confianza, 3),
                "metodo": METODO, "evidencia": self.evidencia}


class ClasificadorTematico:
    def __init__(self, categorias: dict[str, str], terminos: dict[str, list[str]] = TERMINOS):
        """categorias: slug -> id (de la base de datos)."""
        self.categorias = categorias
        self._patrones = {
            slug: re.compile(r"\b(" + "|".join(lista) + r")\b")
            for slug, lista in terminos.items() if slug in categorias
        }

    def clasificar(self, titulo: str, cuerpo: str | None = None) -> list[Etiqueta]:
        titulo_n, cuerpo_n = normalizar(titulo), normalizar(cuerpo or "")
        etiquetas = []
        for slug, patron in self._patrones.items():
            en_titulo = [m.group(0) for m in patron.finditer(titulo_n)]
            en_cuerpo = [m.group(0) for m in patron.finditer(cuerpo_n)]
            puntaje = 2 * len(en_titulo) + len(en_cuerpo)
            if puntaje < UMBRAL:
                continue
            encontrados = list(dict.fromkeys(en_titulo + en_cuerpo))
            etiquetas.append(
                Etiqueta(
                    categoria_id=self.categorias[slug],
                    slug=slug,
                    confianza=min(0.9, 0.3 + 0.1 * puntaje),
                    evidencia=", ".join(encontrados[:8]),
                )
            )
        return sorted(etiquetas, key=lambda e: -e.confianza)
