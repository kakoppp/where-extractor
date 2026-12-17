from datetime import date, datetime, timezone

from extractor.nlp.fecha_evento import estimar

# Miércoles 16 de diciembre de 2026, 13:00 hora de Chile (16:00 UTC)
PUB = datetime(2026, 12, 16, 16, 0, tzinfo=timezone.utc)


def test_fecha_explicita():
    f = estimar("El pasado sábado 12 de diciembre, el restaurante sufrió un robo.", PUB)
    assert (f.fecha, f.precision) == (date(2026, 12, 12), "exacta")
    assert "12 de diciembre" in f.evidencia


def test_ayer_y_hoy():
    assert estimar("Ayer en la tarde se registró un incendio.", PUB).fecha == date(2026, 12, 15)
    assert estimar("Esta madrugada se registró un choque.", PUB).fecha == date(2026, 12, 16)


def test_dia_de_la_semana_pasado():
    f = estimar("El robo ocurrió el pasado sábado en un local.", PUB)
    assert (f.fecha, f.precision) == (date(2026, 12, 12), "exacta")


def test_anoche_es_aproximada():
    f = estimar("Anoche se registró una balacera.", PUB)
    assert (f.fecha, f.precision) == (date(2026, 12, 15), "aproximada")


def test_sin_expresion_usa_publicacion_como_aproximada():
    f = estimar("Detienen a sujeto por robo.", PUB)
    assert (f.fecha, f.precision) == (date(2026, 12, 16), "aproximada")


def test_sin_nada_es_desconocida():
    f = estimar("Detienen a sujeto por robo.", None)
    assert (f.fecha, f.precision) == (None, "desconocida")


def test_enero_en_nota_de_diciembre_es_el_anio_siguiente():
    f = estimar("Congreso Futuro se realizará el martes 12 de enero.", PUB)
    assert f.fecha == date(2027, 1, 12)


def test_fecha_historica_con_anio_no_es_el_hecho():
    f = estimar("El dólar recupera los $1.000. No ocurría desde el 18 de julio del 2022.", PUB)
    assert f.fecha == date(2026, 12, 16) and f.precision == "aproximada"


def test_fecha_fuera_del_lead_se_ignora():
    texto = ("Detienen a sujeto por robo. Carabineros lo detuvo en la mañana. El imputado tenía causas. "
             "Su primera detención fue el 3 de marzo.")
    assert estimar(texto, PUB).fecha == date(2026, 12, 16)


def test_fecha_de_fin_de_anio_en_nota_de_enero():
    f = estimar("El hecho ocurrió el 28 de diciembre.", datetime(2027, 1, 5, 15, tzinfo=timezone.utc))
    assert f.fecha == date(2026, 12, 28)
