from extractor.nlp.clasificacion import TERMINOS, ClasificadorTematico

CATEGORIAS = {slug: f"id-{slug}" for slug in TERMINOS}
clasificador = ClasificadorTematico(CATEGORIAS)


def slugs(titulo, cuerpo=""):
    return {e.slug for e in clasificador.clasificar(titulo, cuerpo)}


def test_multietiqueta_hospital_municipal():
    """Ejemplo del documento: salud + política + comunidad."""
    r = slugs(
        "Municipalidad inicia construcción de hospital comunal",
        "El alcalde anunció que el nuevo hospital atenderá a los vecinos del sector. "
        "La comunidad y las juntas de vecinos participaron en el diseño.",
    )
    assert {"salud", "politica", "comunidad"} <= r


def test_seguridad():
    assert "seguridad" in slugs("Detienen a sujetos tras robo con violencia", "Carabineros detuvo a dos personas.")


def test_sin_evidencia_suficiente_no_clasifica():
    assert slugs("Hoy es un día soleado") == set()


def test_evidencia_y_confianza():
    [e, *_] = clasificador.clasificar("Corte de Metro en Línea 1", "El metro informó desvíos de buses.")
    assert e.slug == "transporte"
    assert 0 < e.confianza <= 0.9
    assert "metro" in e.evidencia
