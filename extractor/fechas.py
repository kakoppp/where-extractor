"""Fechas. Regla central (F8): si no se conoce una fecha, se guarda None.
Nunca se reemplaza por la fecha de hoy."""

import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

ZONA_CHILE = ZoneInfo("America/Santiago")


def desde_struct_time(valor: time.struct_time | None) -> datetime | None:
    """feedparser entrega struct_time ya convertido a UTC."""
    if not valor:
        return None
    try:
        return datetime(*valor[:6], tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def desde_texto(valor: str | None) -> datetime | None:
    """Acepta ISO 8601 (metadatos HTML, JSON-LD, APIs) y RFC 822 (RSS)."""
    if not valor or not isinstance(valor, str):
        return None
    valor = valor.strip()
    try:
        fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        try:
            fecha = parsedate_to_datetime(valor)
        except (TypeError, ValueError, IndexError):
            return None
    if fecha.tzinfo is None:
        # Sin zona horaria: los medios chilenos suelen publicar en hora de Chile.
        # Se interpreta como America/Santiago (el valor original queda en datos_crudos).
        fecha = fecha.replace(tzinfo=ZONA_CHILE)
    return fecha


def generar_ventanas(dias_atras: int = 90, ventana_dias: int = 10) -> list[tuple[str, str]]:
    """Divide los últimos `dias_atras` días en ventanas (rescatado del proyecto
    anterior). Útil para cargar historial desde APIs que aceptan rangos."""
    hoy = datetime.today()
    ventanas: list[tuple[str, str]] = []
    cursor = hoy
    while (hoy - cursor).days < dias_atras:
        antes = cursor.strftime("%Y-%m-%d")
        cursor -= timedelta(days=ventana_dias)
        despues = cursor.strftime("%Y-%m-%d")
        ventanas.append((despues, antes))
    return ventanas
