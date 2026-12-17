from datetime import date

from extractor.nlp.agrupacion import Agrupador, Publicacion
from tests.conftest import comunas_del_seed

NOMBRES = [c.nombre for c in comunas_del_seed()]
D = date(2026, 12, 16)


def pub(id, fuente, titulo, cuerpo="", fecha=D, comunas=(), categorias=()):
    return Publicacion(id, fuente, titulo, cuerpo, fecha, set(comunas), set(categorias))


# Ruido de fondo: sin un corpus, el IDF no distingue palabras comunes de raras.
RELLENO = [
    pub(f"r{i}", "x", t, categorias={"politica"}) for i, t in enumerate([
        "Gobierno anuncia nuevo plan de vivienda para familias",
        "Senado aprueba proyecto de ley de pensiones",
        "Banco Central mantiene la tasa de interÃ©s",
        "Colo-Colo anuncia refuerzos para la prÃ³xima temporada",
        "Alcaldes piden mÃ¡s recursos para seguridad municipal",
        "Detienen a sujeto por robo de cables en la vÃ­a pÃºblica",
        "Carabineros detiene a conductor en estado de ebriedad",
        "Ministerio de Salud lanza campaÃ±a de vacunaciÃ³n",
    ])
]


def agrupar(pubs):
    agrupador = Agrupador(RELLENO + pubs, NOMBRES)
    return {d.noticia_id: (d.evento_id or d.grupo_nuevo) for d in agrupador.agrupar([], pubs)}


def test_mismo_hecho_en_tres_medios_es_un_acontecimiento():
    """Ejemplo del documento: 3 publicaciones -> 1 acontecimiento."""
    pubs = [
        pub("a", "meganoticias", "Capturan en MaipÃº al lÃ­der de la banda transnacional \"Los Pulpos\"",
            "La PDI detuvo a Ã“scar, alias el Pulpo, lÃ­der de la organizaciÃ³n criminal.",
            comunas={"maipu"}, categorias={"seguridad"}),
        pub("b", "cnn", "PDI detuvo al lÃ­der de la banda \"Los Pulpos\" en Chile: estaba en una casa en MaipÃº",
            "El lÃ­der de Los Pulpos, mafia peruana, fue capturado por la PDI.",
            comunas={"maipu"}, categorias={"seguridad"}),
        pub("c", "biobio", "Capturado en MaipÃº lÃ­der de \"Los Pulpos\", mafia peruana con tentÃ¡culos en varios paÃ­ses",
            "La organizaciÃ³n criminal Los Pulpos opera en varios paÃ­ses de AmÃ©rica.",
            comunas={"maipu"}, categorias={"seguridad"}),
    ]
    grupos = agrupar(pubs)
    assert len(set(grupos.values())) == 1


def test_limpia_sufijo_del_medio():
    from extractor.texto import limpiar_titulo
    assert limpiar_titulo("Capturan a líder de banda - Meganoticias") == "Capturan a líder de banda"
    assert limpiar_titulo("Kast - Boric: el debate") == "Kast - Boric: el debate"


def test_dos_robos_misma_comuna_mismo_dia_no_se_unen():
    """El documento advierte que no son necesariamente el mismo acontecimiento."""
    pubs = [
        pub("a", "tvn", "Robo a local comercial en MaipÃº", "Delincuentes robaron una botillerÃ­a en avenida Pajaritos.",
            comunas={"maipu"}, categorias={"seguridad"}),
        pub("b", "chv", "Asalto a farmacia en MaipÃº", "Sujetos armados asaltaron una farmacia en la villa Los HÃ©roes.",
            comunas={"maipu"}, categorias={"seguridad"}),
    ]
    grupos = agrupar(pubs)
    assert grupos["a"] != grupos["b"]


def test_comunas_distintas_bloquean():
    pubs = [
        pub("a", "x", "Incendio afecta a vivienda en Renca", "Bomberos controlÃ³ el incendio.", comunas={"renca"}),
        pub("b", "y", "Incendio afecta a vivienda en La Florida", "Bomberos controlÃ³ el incendio.", comunas={"florida"}),
    ]
    grupos = agrupar(pubs)
    assert grupos["a"] != grupos["b"]


def test_fechas_lejanas_bloquean():
    a = pub("a", "x", "Corte de agua en sectores de Ã‘uÃ±oa", fecha=date(2026, 12, 1))
    b = pub("b", "y", "Corte de agua en sectores de Ã‘uÃ±oa", fecha=date(2026, 12, 15))
    grupos = agrupar([a, b])
    assert grupos["a"] != grupos["b"]


def test_se_agrega_a_un_acontecimiento_existente():
    existente = pub("e", "x", "Capturan al lÃ­der de la banda Los Pulpos en MaipÃº",
                    "La PDI capturÃ³ al lÃ­der de Los Pulpos.", comunas={"maipu"})
    existente.evento_id = "EV1"
    nueva = pub("n", "y", "LÃ­der de Los Pulpos capturado en MaipÃº queda en prisiÃ³n preventiva",
                "El lÃ­der de la banda Los Pulpos fue formalizado.", comunas={"maipu"})
    agrupador = Agrupador(RELLENO + [existente, nueva], NOMBRES)
    [d] = agrupador.agrupar([existente], [nueva])
    assert d.evento_id == "EV1"
    assert d.detalle["publicacion_mas_parecida"] == "e"
    assert "pulpos" in d.detalle["entidades_compartidas"]
