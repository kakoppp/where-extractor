"""Agrupación de publicaciones en acontecimientos (F4), versión 1.

Varias publicaciones (de uno o varios medios) sobre el mismo hecho deben
contar como UN acontecimiento. Se comparan:

    texto      similitud coseno TF-IDF de título (doble peso) + cuerpo,
               sin nombres de comunas (la ubicación se evalúa aparte)
    entidades  nombres propios, cifras y expresiones entre comillas
               compartidas (las muy frecuentes en el corpus no cuentan)
    ubicación  comunas donde 'ocurrió' el hecho
    fecha      fecha estimada del acontecimiento
    tema       categorías

Reglas de bloqueo (nunca se agrupa):
    * comunas de ocurrencia conocidas en ambas y sin ninguna en común
    * fechas del acontecimiento a más de VENTANA_DIAS de distancia

Es conservador a propósito: dos robos en la misma comuna el mismo día
comparten ubicación, fecha y tema, pero eso suma como máximo 0.15; para
agruparse necesitan además texto o entidades en común. Ante la duda, quedan
como acontecimientos separados (el error de unir hechos distintos esconde
información; el de no unirlos se corrige en revisión humana).

La estructura permite sumar después similitud semántica con embeddings
como un componente más de `similitud`.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from extractor.texto import limpiar_titulo, normalizar

METODO = "similitud_v1"
UMBRAL = 0.42
MIN_TEXTO = 0.22          # aunque el puntaje total alcance, el texto debe parecerse algo
UMBRAL_FUSION_PROMEDIO = 0.38   # similitud media entre todos los pares de dos grupos a fusionar
VENTANA_DIAS = 3
MAX_FRECUENCIA_ENTIDAD = 0.05   # entidades en más del 5% del corpus no distinguen hechos...
MIN_FRECUENCIA_COMUN = 15        # ...pero sólo si aparecen en al menos 15 publicaciones
# Instituciones que aparecen en hechos muy distintos: compartirlas no indica nada.
ENTIDADES_GENERICAS = {
    "pdi", "carabineros", "fiscalia", "ministerio publico", "gobierno", "chile", "santiago", "bomberos",
    "senapred", "minsal", "mineduc", "municipalidad", "corte suprema", "corte de apelaciones",
    "congreso", "senado", "camara de diputados", "presidente", "ministro", "ministra",
}

PESOS = {"texto": 0.6, "entidades": 0.25, "ubicacion": 0.1, "tema": 0.05}

STOPWORDS = set("""
a al algo algun alguna algunas alguno algunos ante antes aqui asi aun bajo bien cada como con contra cual
cuales cuando de del desde donde dos durante e el ella ellas ello ellos en entre era eran es esa esas ese eso
esos esta estaba estan estar estas este esto estos fue fueron ha habia han hasta hay la las le les lo los mas
me mi muy nada ni no nos o otra otras otro otros para pero poco por porque que quien quienes se segun ser si
sido siendo sin sobre su sus tambien tan tanto te tiene tienen todo todos tras tu un una uno unos y ya yo
tras luego ademas mientras nuevo nueva nuevos nuevas hace hacia tras sera seran ser estan esta dijo dice
segun ano anos dia dias tras chile chilena chileno santiago region metropolitana
""".split())

_TOKEN = re.compile(r"[a-z0-9]+")
_ENTIDAD = re.compile(
    r"(?:[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+(?:\s+(?:de|del|la|las|los|y)?\s*[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+)*)"
    r"|[«\"“]([^»\"”]{3,60})[»\"”]"
    r"|\b\d+(?:[.,]\d+)?\s*(?:millones|mil|años|personas|detenidos|heridos|muertos|kilos|%)"
)
_ARTICULOS_INICIALES = {"el", "la", "los", "las", "un", "una", "en", "de", "por", "tras", "con", "al", "del"}


@dataclass
class Publicacion:
    id: str
    fuente_id: str
    titulo: str
    cuerpo: str
    fecha_evento: date | None
    comunas_ocurrio: set[str] = field(default_factory=set)
    categorias: set[str] = field(default_factory=set)
    evento_id: str | None = None


@dataclass
class Decision:
    noticia_id: str
    evento_id: str | None          # None => crear acontecimiento nuevo
    grupo_nuevo: str | None        # clave del grupo nuevo (id de su primera publicación)
    similitud: float | None
    detalle: dict


def _stem(token: str) -> str:
    return token[:6] if len(token) > 6 else token


class Agrupador:
    def __init__(self, corpus: list[Publicacion], nombres_comunas: list[str]):
        self._comunas = re.compile(
            r"\b(" + "|".join(sorted((re.escape(normalizar(c)) for c in nombres_comunas), key=len, reverse=True)) + r")\b"
        ) if nombres_comunas else None
        self._tokens: dict[str, Counter] = {}
        self._entidades: dict[str, set[str]] = {}
        for p in corpus:
            self._preparar(p)
        n = max(len(corpus), 1)
        df = Counter(t for c in self._tokens.values() for t in c)
        self._idf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in df.items()}
        self._idf_defecto = math.log(1 + n) + 1
        dfe = Counter(e for s in self._entidades.values() for e in s)
        limite = max(MIN_FRECUENCIA_COMUN, MAX_FRECUENCIA_ENTIDAD * n)
        self._entidades_comunes = {e for e, d in dfe.items() if d > limite} | ENTIDADES_GENERICAS
        self._vectores: dict[str, dict[str, float]] = {}
        self._cache: dict[tuple[str, str], tuple[float, dict]] = {}

    # -- representación ---------------------------------------------------
    def _preparar(self, p: Publicacion) -> None:
        if p.id in self._tokens:
            return
        def tokens(texto: str) -> list[str]:
            norm = normalizar(texto)
            if self._comunas:
                norm = self._comunas.sub(" ", norm)
            return [_stem(t) for t in _TOKEN.findall(norm) if t not in STOPWORDS and len(t) > 2]
        titulo = limpiar_titulo(p.titulo)
        conteo = Counter(tokens(titulo) * 2 + tokens(p.cuerpo))
        self._tokens[p.id] = conteo
        self._entidades[p.id] = self._extraer_entidades(f"{titulo}. {p.cuerpo}")

    def _extraer_entidades(self, texto: str) -> set[str]:
        entidades = set()
        for m in _ENTIDAD.finditer(texto):
            valor = normalizar(m.group(1) or m.group(0)).strip()
            palabras = valor.split()
            while palabras and palabras[0] in _ARTICULOS_INICIALES:
                palabras.pop(0)
            valor = " ".join(palabras)
            if len(valor) < 4 or valor in STOPWORDS:
                continue
            # Una sola palabra con mayúscula al inicio de una oración suele ser
            # sólo la primera palabra ("Detienen a..."), no un nombre propio.
            inicio_oracion = m.start() == 0 or texto[max(0, m.start() - 2):m.start()] in (". ", ": ", "\n", "? ", "! ")
            if len(palabras) == 1 and inicio_oracion and not m.group(1):
                continue
            if self._comunas and self._comunas.fullmatch(valor):
                continue
            entidades.add(valor)
        return entidades

    def _vector(self, pid: str) -> dict[str, float]:
        if pid not in self._vectores:
            v = {t: c * self._idf.get(t, self._idf_defecto) for t, c in self._tokens[pid].items()}
            norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
            self._vectores[pid] = {t: x / norma for t, x in v.items()}
        return self._vectores[pid]

    # -- similitud ----------------------------------------------------------
    def similitud(self, a: Publicacion, b: Publicacion) -> tuple[float, dict]:
        clave = (a.id, b.id) if a.id < b.id else (b.id, a.id)
        if clave not in self._cache:
            self._cache[clave] = self._similitud(a, b)
        return self._cache[clave]

    def _similitud(self, a: Publicacion, b: Publicacion) -> tuple[float, dict]:
        self._preparar(a)
        self._preparar(b)

        if a.fecha_evento and b.fecha_evento:
            dias = abs((a.fecha_evento - b.fecha_evento).days)
            if dias > VENTANA_DIAS:
                return 0.0, {"bloqueo": f"fechas a {dias} días"}
        else:
            dias = None
        if a.comunas_ocurrio and b.comunas_ocurrio and not (a.comunas_ocurrio & b.comunas_ocurrio):
            return 0.0, {"bloqueo": "ocurrieron en comunas distintas"}

        va, vb = self._vector(a.id), self._vector(b.id)
        texto = sum(x * vb.get(t, 0.0) for t, x in va.items())

        ea = self._entidades[a.id] - self._entidades_comunes
        eb = self._entidades[b.id] - self._entidades_comunes
        compartidas = ea & eb
        entidades = len(compartidas) / min(len(ea), len(eb)) if ea and eb else 0.0
        entidades = min(entidades, 1.0)

        ubicacion = 1.0 if a.comunas_ocurrio & b.comunas_ocurrio else 0.0
        tema = 1.0 if a.categorias & b.categorias else 0.0

        puntaje = (PESOS["texto"] * texto + PESOS["entidades"] * entidades
                   + PESOS["ubicacion"] * ubicacion + PESOS["tema"] * tema)
        if dias:
            puntaje *= 1 - 0.1 * dias
        if a.categorias and b.categorias and not (a.categorias & b.categorias):
            puntaje *= 0.8

        return puntaje, {
            "texto": round(texto, 3),
            "entidades": round(entidades, 3),
            "entidades_compartidas": sorted(compartidas)[:10],
            "ubicacion": ubicacion,
            "tema": tema,
            "dias": dias,
            "puntaje": round(puntaje, 3),
        }

    # -- agrupación incremental ---------------------------------------------
    def agrupar(self, existentes: list[Publicacion], pendientes: list[Publicacion]) -> list[Decision]:
        """Asigna cada pendiente a un acontecimiento existente, a uno creado en
        esta misma ejecución, o a uno nuevo. Las pendientes se procesan en orden
        cronológico, así que un grupo nuevo puede recibir las siguientes."""
        miembros: dict[str, list[Publicacion]] = {}
        for p in existentes:
            if p.evento_id:
                miembros.setdefault(p.evento_id, []).append(p)

        # noticia_id -> (grupo, similitud, detalle)
        asignacion: dict[str, tuple[str, float | None, dict]] = {}
        orden = sorted(pendientes, key=lambda p: (p.fecha_evento or date.max, p.id))
        for p in orden:
            mejor: tuple[float, str, dict, str] | None = None   # (puntaje, grupo, detalle, con)
            for grupo, lista in miembros.items():
                comunas_grupo = set().union(*(m.comunas_ocurrio for m in lista))
                if p.comunas_ocurrio and comunas_grupo and not (p.comunas_ocurrio & comunas_grupo):
                    continue
                for m in lista:
                    puntaje, detalle = self.similitud(p, m)
                    if mejor is None or puntaje > mejor[0]:
                        mejor = (puntaje, grupo, detalle, m.id)

            if mejor and self._es_enlace(mejor[0], mejor[2]):
                grupo = mejor[1]
                asignacion[p.id] = (grupo, mejor[0], {**mejor[2], "publicacion_mas_parecida": mejor[3]})
                miembros[grupo].append(p)
            else:
                grupo = f"nuevo:{p.id}"
                cercano = {"mas_cercano": round(mejor[0], 3), **mejor[2]} if mejor else {}
                asignacion[p.id] = (grupo, None, {"crea_evento": True, **cercano})
                miembros[grupo] = [p]

        self._fusionar(miembros, asignacion)

        decisiones = []
        for pid, (grupo, similitud, detalle) in asignacion.items():
            es_nuevo = grupo.startswith("nuevo:")
            decisiones.append(Decision(pid, None if es_nuevo else grupo,
                                       grupo[6:] if es_nuevo else None, similitud, detalle))
        return decisiones

    @staticmethod
    def _es_enlace(puntaje: float, detalle: dict) -> bool:
        return puntaje >= UMBRAL and detalle.get("texto", 0) >= MIN_TEXTO

    def _fusionar(self, miembros: dict[str, list[Publicacion]],
                  asignacion: dict[str, tuple[str, float | None, dict]]) -> None:
        """El orden cronológico puede partir un mismo hecho en dos grupos.
        Se unen dos grupos (al menos uno creado en esta ejecución) si hay
        DOS o más enlaces fuertes entre sus publicaciones: un solo enlace
        no basta, para no encadenar hechos distintos (A~B, B~C, pero A≠C)."""
        hubo_fusion = True
        while hubo_fusion:
            hubo_fusion = False
            grupos = list(miembros)
            for i, ga in enumerate(grupos):
                for gb in grupos[i + 1:]:
                    if ga not in miembros or gb not in miembros:
                        continue
                    if not (ga.startswith("nuevo:") or gb.startswith("nuevo:")):
                        continue   # dos acontecimientos ya guardados: se deja a revisión humana
                    enlaces = [
                        (s, a.id, b.id) for a in miembros[ga] for b in miembros[gb]
                        for s, d in [self.similitud(a, b)] if self._es_enlace(s, d)
                    ]
                    if len(enlaces) < 2:
                        continue
                    # Además, los grupos deben parecerse EN CONJUNTO (enlace promedio),
                    # no sólo por un par: evita unir "IPoM del Banco Central" con
                    # "proyección de la Cepal" por compartir vocabulario económico.
                    todos = [self.similitud(a, b)[0] for a in miembros[ga] for b in miembros[gb]]
                    if sum(todos) / len(todos) < UMBRAL_FUSION_PROMEDIO:
                        continue
                    # Se conserva el grupo ya guardado; si ambos son nuevos, el más grande.
                    destino, origen = (ga, gb)
                    if ga.startswith("nuevo:") and (not gb.startswith("nuevo:") or len(miembros[gb]) > len(miembros[ga])):
                        destino, origen = gb, ga
                    mejor = max(enlaces)
                    for p in miembros[origen]:
                        if p.id in asignacion:
                            asignacion[p.id] = (destino, round(mejor[0], 3), {
                                "fusion": True,
                                "enlaces": [{"puntaje": round(s, 3), "a": a, "b": b} for s, a, b in enlaces[:5]],
                            })
                    miembros[destino].extend(miembros.pop(origen))
                    hubo_fusion = True
