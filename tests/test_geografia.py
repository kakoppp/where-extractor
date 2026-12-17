from tests.conftest import comunas_del_seed


def relaciones(asignaciones):
    return {(a.comuna, a.tipo_relacion) for a in asignaciones}


def test_seed_tiene_las_52_comunas():
    assert len(comunas_del_seed()) == 52


def test_caso_maipu_reunion_en_santiago_centro(detector):
    """Ejemplo del documento: la reunión es en Santiago Centro y participa el
    alcalde de Maipú. Maipú NO debe quedar como lugar del hecho."""
    r = detector.detectar(
        "Alcalde de Maipú participa en reunión de seguridad",
        "La reunión se realizó en Santiago Centro y contó con la presencia del alcalde de Maipú.",
    )
    rel = relaciones(r)
    assert ("Maipú", "relacionada") in rel
    assert ("Maipú", "ocurrio_en") not in rel
    assert ("Santiago", "ocurrio_en") in rel


def test_ocurrio_en_con_comuna_explicita(detector):
    r = detector.detectar("Robo a local comercial", "El robo ocurrió en la comuna de Puente Alto durante la madrugada.")
    [a] = [a for a in r if a.comuna == "Puente Alto"]
    assert a.tipo_relacion == "ocurrio_en"
    assert a.confianza >= 0.8
    assert "Puente Alto" in a.evidencia


def test_afectada(detector):
    r = detector.detectar("Corte de agua", "Aguas Andinas anunció un corte de agua que dejará sin suministro a vecinos de La Pintana.")
    assert ("La Pintana", "afectada") in relaciones(r)


def test_santiago_como_ciudad_no_es_hecho_en_la_comuna(detector):
    r = detector.detectar("Lluvias en Santiago", "SANTIAGO.- Se esperan lluvias en Santiago y la Región Metropolitana de Santiago.")
    assert ("Santiago", "ocurrio_en") not in relaciones(r)


def test_nombre_ambiguo_en_minusculas_no_cuenta(detector):
    r = detector.detectar("Ciclistas suben la colina", "Subieron una colina con gran independencia.")
    nombres = {a.comuna for a in r}
    assert "Colina" not in nombres
    assert "Independencia" not in nombres


def test_calle_con_nombre_de_comuna_no_es_la_comuna(detector):
    r = detector.detectar("Choque en avenida Independencia", "Un choque ocurrió en avenida Independencia.")
    assert ("Independencia", "ocurrio_en") not in relaciones(r)


def test_lugar_especifico(detector):
    r = detector.detectar("Incendio", "Un incendio se registró en la población La Bandera de San Ramón.")
    [a] = [a for a in r if a.comuna == "San Ramón"]
    assert a.tipo_relacion == "ocurrio_en"
    assert a.lugar_especifico and "La Bandera" in a.lugar_especifico


def test_sin_tildes_tambien_se_detecta(detector):
    r = detector.detectar("Detenidos en Nunoa", "Carabineros detuvo a dos personas en Nunoa.")
    assert ("Ñuñoa", "ocurrio_en") in relaciones(r)


def test_titular_con_comuna_y_dos_puntos(detector):
    r = detector.detectar("Macul: un detenido tras persecución de auto clonado")
    assert ("Macul", "ocurrio_en") in relaciones(r)


def test_en_lugar_de_comuna(detector):
    r = detector.detectar("Carabinero abatió a sujeto tras asalto armado en feria navideña de San Joaquín")
    assert ("San Joaquín", "ocurrio_en") in relaciones(r)


def test_enumeracion_hereda_relacion(detector):
    r = detector.detectar(
        "Posible corte de agua",
        "La interrupción del suministro afectaría a sectores acotados de Las Condes, Vitacura y Lo Barnechea.",
    )
    rel = relaciones(r)
    assert {("Las Condes", "afectada"), ("Vitacura", "afectada"), ("Lo Barnechea", "afectada")} <= rel


def test_aeropuerto_de_santiago_no_es_la_comuna(detector):
    r = detector.detectar("Tráfico aéreo repunta en el aeropuerto de Santiago")
    assert ("Santiago", "ocurrio_en") not in relaciones(r)


def test_comunas_rurales_incluidas(detector):
    r = detector.detectar("Incendio forestal", "El incendio afecta a sectores de Tiltil y avanza en San José de Maipo.")
    nombres = {a.comuna for a in r}
    assert {"Tiltil", "San José de Maipo"} <= nombres
