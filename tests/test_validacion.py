from extractor.nlp import citas, importancia, sentimiento
from extractor.nlp.corroboracion import Miembro, evaluar


def m(nid, fuente, grupo, citadas=(), cifras=None, estado="activa", desmiente=False):
    return Miembro(nid, fuente, grupo, True, list(citadas), cifras or {}, estado, desmiente)


# ---------------------------------------------------------------- citas
def test_fuente_citada_con_atribucion():
    texto = "Detienen a dos sujetos. Según informó Carabineros, los detenidos tenían antecedentes."
    assert citas.fuentes_citadas(texto) == ["carabineros"]


def test_mencion_sin_atribucion_no_es_cita():
    assert citas.fuentes_citadas("Carabineros patrulla la zona.") == []


def test_cifras():
    texto = "El accidente dejó dos fallecidos y 5 heridos. Tres personas fueron detenidas."
    assert citas.cifras(texto) == {"fallecidos": 2, "heridos": 5, "detenidos": 3}


# ---------------------------------------------------------- corroboración
def test_mismo_grupo_no_es_independiente():
    """Diez notas del mismo grupo cuentan como UN medio independiente."""
    r = evaluar([m("1", "a", "G1"), m("2", "b", "G1"), m("3", "c", "G1")])
    assert r.detalle["grupos_independientes"] == 1
    assert r.estado == "pendiente"


def test_alta_requiere_independencia_y_respaldo():
    r = evaluar([m("1", "a", "G1", ["carabineros"]), m("2", "b", "G2", ["carabineros"])])
    assert r.estado == "alta"
    assert r.detalle["antecedentes_oficiales"] == ["carabineros"]


def test_independientes_sin_respaldo_es_limitada():
    r = evaluar([m("1", "a", "G1"), m("2", "b", "G2")])
    assert r.estado == "limitada"


def test_misma_fuente_original_no_oficial_no_basta():
    r = evaluar([m("1", "a", "G1", ["redes_sociales"]), m("2", "b", "G2", ["redes_sociales"])])
    assert r.detalle["misma_fuente_original"] is True
    assert r.estado == "limitada"


def test_un_medio_con_antecedente_oficial_es_limitada():
    assert evaluar([m("1", "a", "G1", ["pdi"])]).estado == "limitada"


def test_cifras_discrepantes_requieren_revision():
    r = evaluar([m("1", "a", "G1", ["carabineros"], {"fallecidos": 2}),
                 m("2", "b", "G2", ["carabineros"], {"fallecidos": 3})])
    assert r.estado == "pendiente"
    assert r.detalle["discrepancias"] == {"fallecidos": [2, 3]}


def test_desmentido_o_retiro_es_contradictoria():
    assert evaluar([m("1", "a", "G1"), m("2", "b", "G2", desmiente=True)]).estado == "contradictoria"
    assert evaluar([m("1", "a", "G1"), m("2", "b", "G2", estado="retirada")]).estado == "contradictoria"


def test_nota_unica_que_informa_un_desmentido_no_es_contradictoria():
    assert evaluar([m("1", "a", "G1", desmiente=True)]).estado != "contradictoria"


def test_grupo_desconocido_cuenta_como_propio():
    r = evaluar([m("1", "a", None, ["pdi"]), m("2", "b", None, ["pdi"])])
    assert r.detalle["grupos_independientes"] == 2


# ----------------------------------------------------------- sentimiento
def test_sentimiento():
    assert sentimiento.analizar("Inauguran nuevo hospital y celebran el logro").tono == "positivo"
    assert sentimiento.analizar("Balacera deja dos muertos y tres heridos").tono == "negativo"
    assert sentimiento.analizar("Concejo municipal sesiona el martes").tono == "neutral"


# ------------------------------------------------------------ importancia
def test_ejemplos_de_importancia_del_documento():
    corte = importancia.evaluar("Corte de agua afectará a 20.000 clientes en varios sectores", {"comunidad"}, 3, False)
    assert corte.importancia == "alta"
    assert corte.personas_afectadas == 20000 and "20.000 clientes" in corte.personas_afectadas_fuente

    feria = importancia.evaluar("Municipio inaugura nueva feria comunal", {"comunidad"}, 1, False)
    assert feria.importancia == "media"

    cultural = importancia.evaluar("Taller de pintura en biblioteca", {"deportes-cultura"}, 1, True)
    assert cultural.importancia == "baja"

    emergencia = importancia.evaluar("Emergencia por incendio: 150 familias evacuadas", {"medioambiente"}, 1, False)
    assert emergencia.importancia == "alta" and emergencia.gravedad == "alta"


def test_importancia_no_depende_de_cantidad_de_publicaciones():
    una = importancia.evaluar("Concierto en el parque", {"deportes-cultura"}, 1, False)
    diez = importancia.evaluar(" ".join(["Concierto en el parque."] * 10), {"deportes-cultura"}, 1, False)
    assert una.importancia == diez.importancia
