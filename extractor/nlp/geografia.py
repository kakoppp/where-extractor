"""Identificación geográfica por reglas (F3), versión 1.

Mencionar una comuna no significa que el hecho haya ocurrido allí. Cada
mención se clasifica según su contexto inmediato en:

    ocurrio_en   "El robo ocurrió en Puente Alto", "en la comuna de Maipú"
    afectada     "vecinos de La Pintana", "corte de agua en Ñuñoa"
    relacionada  "el alcalde de Maipú", "la Municipalidad de Renca"
    mencionada   cualquier otra mención (nunca suma a estadísticas de hechos)

y se guarda con confianza y con la oración que lo justifica (evidencia).
Es deliberadamente conservador: ante la duda, 'mencionada'.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from extractor.texto import normalizar, oraciones

METODO = "reglas_v1"

# Menciones que contienen el nombre de una comuna pero NO se refieren a ella.
_EXCLUSIONES = [
    r"region metropolitana de santiago", r"metropolitana de santiago", r"gran santiago",
    r"santiago de chile", r"provincia de (santiago|cordillera|chacabuco|maipo|melipilla|talagante)",
    r"universidad de santiago", r"santiago wanderers", r"santiago morning", r"santiago city",
    r"san pedro de la paz", r"san pedro de atacama", r"maipu,? mendoza", r"recoleta,? buenos aires",
    r"rio maipo", r"cajon del maipo",
]
_RE_EXCLUSIONES = re.compile("|".join(_EXCLUSIONES))

# Calles, estaciones y lugares que llevan nombre de comuna ("avenida Independencia").
_ANTES_LUGAR_CON_NOMBRE = re.compile(
    r"\b(calle|avenida|av\.?|pasaje|autopista|ruta|metro|estacion|linea \d+ .{0,10}estacion|parque|cerro|plaza|mall|costanera)\s+(de\s+)?$"
)
_ANTES_RELACIONADA = re.compile(
    r"\b(alcalde|alcaldesa|alcaldia|municipalidad|municipio|concejal|concejala|concejales|concejo municipal|"
    r"edil|jefe comunal|corporacion municipal|diputad[oa]s?|senador(a|es)?|delegad[oa]|"
    r"club|equipo|universidad|hospital|cesfam|consultorio|liceo|colegio|escuela|comisaria|tenencia|"
    r"juzgado|tribunal|fiscalia local)( [\w\.]+){0,2} (de|por) $"
)
_ANTES_AFECTADA = re.compile(
    r"(\b(vecinos|vecinas|habitantes|residentes|pobladores|familias|usuarios|hogares|clientes|sectores|zonas)"
    r"( [\w\.]+){0,2} (de|en) $)"
    r"|(\b(afecta\w*|corte\w* de (agua|luz|suministro|energia)|sin (agua|luz|suministro)|evacuad\w*|"
    r"damnificad\w*|alerta\w*)\b[^.]{0,60}\b(en|de|a) $)"
)
_ANTES_OCURRIO_EXPLICITO = re.compile(r"\b(en )?la comuna de $|\bcomuna de $")
_ANTES_OCURRIO_LUGAR = re.compile(
    r"\b(sector|poblacion|villa|barrio|condominio|centro|casco historico|calle [^,.]{1,40}|"
    r"avenida [^,.]{1,40}|pasaje [^,.]{1,40}),? (\w+ ){0,4}(de|en) $"
)
_ANTES_OCURRIO_VERBO = re.compile(
    r"\b(ocurri\w*|registr\w*|produj\w*|tuvo lugar|detenid\w*|asaltad\w*|robad\w*|balead\w*|baleo|"
    r"incendio|choque|colision|accidente|atropell\w*|inaugur\w*|realiz\w*|celebr\w*|desarroll\w*|"
    r"llev\w* a cabo|abri\w*|construccion|construir\w*|hallad\w*|encontrad\w*)\b[^.]{0,60}\ben $"
)
_ANTES_EN = re.compile(r"\ben $")
# "asalto en feria navideña de San Joaquín", "en un local del centro de Maipú"
_ANTES_EN_LUGAR_DE = re.compile(r"\ben (el |la |los |las |un |una )?[^,.;:]{1,40} (de|del) $")
# Separador entre comunas enumeradas: "Las Condes, Vitacura y Lo Barnechea"
_ENUMERACION = re.compile(r"^\s*(,|y|e|,\s*y)\s*$")

_LUGAR = re.compile(
    r"\b(?:[Cc]alle|[Aa]venida|[Aa]v\.|[Pp]asaje|[Pp]oblación|[Vv]illa|[Ss]ector|[Pp]laza|[Pp]arque|"
    r"[Aa]utopista|[Ee]stación|[Cc]erro)\s+"
    r"[A-ZÁÉÍÓÚÑ0-9][\wáéíóúñ\.]*(?:\s+(?:de|del|la|las|los|y|[A-ZÁÉÍÓÚÑ0-9][\wáéíóúñ\.]*))*"
)
_DATELINE = re.compile(r"^\s*[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ ]{2,30}(,\s*[A-Za-zÁÉÍÓÚÑáéíóúñ ]{2,20})?\s*(\.-|\.–|–|—)\s*")
_CONECTORES = {"de", "del", "la", "las", "los", "el", "y"}
# Comunas cuyo nombre es también el de la ciudad: "en Santiago" casi nunca
# significa la comuna. Sólo se acepta 'ocurrio_en' con contexto explícito.
_NOMBRE_CIUDAD = {"santiago"}


@dataclass
class ComunaRef:
    id: str
    nombre: str
    alias: list[str]
    ambigua: bool


@dataclass
class Asignacion:
    comuna_id: str
    comuna: str
    tipo_relacion: str
    confianza: float
    evidencia: str
    lugar_especifico: str | None = None

    def como_fila(self) -> dict:
        return {**self.__dict__, "confianza": round(self.confianza, 3), "metodo": METODO}


def _capitalizada(original: str) -> bool:
    """'La Florida' sí, 'la florida' no (para nombres ambiguos)."""
    palabras = [p for p in original.split() if p.lower() not in _CONECTORES]
    return all(p[:1].isupper() for p in palabras)


class DetectorGeografico:
    def __init__(self, comunas: list[ComunaRef]):
        self.comunas = comunas
        self._patrones: list[tuple[ComunaRef, str, re.Pattern]] = []
        for c in comunas:
            for termino in [c.nombre, *c.alias]:
                patron = re.compile(r"(?<!\w)" + re.escape(normalizar(termino)) + r"(?!\w)")
                self._patrones.append((c, termino, patron))

    @classmethod
    def desde_filas(cls, filas: list[dict]) -> "DetectorGeografico":
        return cls([ComunaRef(f["id"], f["nombre"], list(f["alias"] or []), f["nombre_ambiguo"]) for f in filas])

    # ------------------------------------------------------------------
    def detectar(self, titulo: str, cuerpo: str | None = None) -> list[Asignacion]:
        cuerpo = _DATELINE.sub("", cuerpo or "", count=1)
        texto = f"{titulo}\n{cuerpo}"
        norm = normalizar(texto)
        tramos = [(0, len(titulo))] + [(a + len(titulo) + 1, b + len(titulo) + 1) for a, b in oraciones(cuerpo)]
        excluidos = [m.span() for m in _RE_EXCLUSIONES.finditer(norm)]

        menciones = self._menciones(texto, norm, excluidos)
        mejores: dict[tuple[str, str], Asignacion] = {}
        anterior: tuple[int, str, float] | None = None   # (fin, tipo, confianza) de la mención previa
        for inicio, fin, comuna, termino in menciones:
            ora_a, ora_b = next(((a, b) for a, b in tramos if a <= inicio < b), (0, len(texto)))
            antes = norm[max(ora_a, inicio - 100):inicio]

            if anterior and anterior[0] >= ora_a and _ENUMERACION.match(norm[anterior[0]:inicio]):
                # En una enumeración, la comuna hereda la relación de la anterior.
                tipo, confianza = anterior[1], anterior[2]
            elif inicio == ora_a == 0 and texto[fin:fin + 1] == ":":
                # Convención de titulares: "Macul: detienen a ..." indica el lugar.
                tipo, confianza = "ocurrio_en", 0.7
            else:
                tipo, confianza = self._relacion(antes, comuna, termino)
            anterior = (fin, tipo, confianza)

            if comuna.ambigua:
                confianza *= 0.8
            if inicio < len(titulo) and tipo == "ocurrio_en":
                confianza = min(0.95, confianza + 0.05)

            oracion = texto[ora_a:ora_b].strip()
            asignacion = Asignacion(
                comuna_id=comuna.id,
                comuna=comuna.nombre,
                tipo_relacion=tipo,
                confianza=confianza,
                evidencia=oracion[:400],
                lugar_especifico=self._lugar(oracion, comuna) if tipo in ("ocurrio_en", "afectada") else None,
            )
            clave = (comuna.id, tipo)
            if clave not in mejores or mejores[clave].confianza < confianza:
                mejores[clave] = asignacion

        # Si una comuna ya tiene una relación concreta, la 'mencionada' sobra.
        con_relacion = {cid for cid, tipo in mejores if tipo != "mencionada"}
        return [a for (cid, tipo), a in mejores.items() if not (tipo == "mencionada" and cid in con_relacion)]

    # ------------------------------------------------------------------
    def _menciones(self, texto: str, norm: str, excluidos: list[tuple[int, int]]):
        candidatas = []
        for comuna, termino, patron in self._patrones:
            for m in patron.finditer(norm):
                a, b = m.span()
                if any(ea <= a and b <= eb for ea, eb in excluidos):
                    continue
                if comuna.ambigua and not _capitalizada(texto[a:b]):
                    continue
                candidatas.append((a, b, comuna, termino))
        # La mención más larga gana ("Santiago Centro" sobre "Santiago").
        candidatas.sort(key=lambda c: (-(c[1] - c[0]), c[0]))
        elegidas: list[tuple[int, int, ComunaRef, str]] = []
        for c in candidatas:
            if all(c[1] <= e[0] or c[0] >= e[1] for e in elegidas):
                elegidas.append(c)
        return sorted(elegidas, key=lambda c: c[0])

    @staticmethod
    def _relacion(antes: str, comuna: ComunaRef, termino: str) -> tuple[str, float]:
        if _ANTES_LUGAR_CON_NOMBRE.search(antes):
            return "mencionada", 0.2
        if _ANTES_RELACIONADA.search(antes):
            return "relacionada", 0.65
        if _ANTES_AFECTADA.search(antes):
            return "afectada", 0.6
        if _ANTES_OCURRIO_EXPLICITO.search(antes):
            return "ocurrio_en", 0.85

        es_ciudad = normalizar(termino) in _NOMBRE_CIUDAD
        if _ANTES_OCURRIO_LUGAR.search(antes):
            return "ocurrio_en", 0.75
        if es_ciudad:
            # "en Santiago" suele ser la ciudad, no la comuna.
            return "mencionada", 0.3
        if _ANTES_OCURRIO_VERBO.search(antes):
            return "ocurrio_en", 0.75
        if _ANTES_EN.search(antes):
            return "ocurrio_en", 0.6
        if _ANTES_EN_LUGAR_DE.search(antes):
            return "ocurrio_en", 0.55
        return "mencionada", 0.4

    @staticmethod
    def _lugar(oracion: str, comuna: ComunaRef) -> str | None:
        nombre = normalizar(comuna.nombre)
        for m in _LUGAR.finditer(oracion):
            lugar = m.group(0)
            # "población La Bandera de San Ramón" -> "población La Bandera"
            corte = normalizar(lugar).find(nombre)
            if corte >= 0:
                lugar = lugar[:corte]
            palabras = lugar.split()
            while palabras and palabras[-1].lower() in _CONECTORES:
                palabras.pop()
            if len(palabras) >= 2:
                return " ".join(palabras)
        return None
