"""Configuración leída desde variables de entorno (.env)."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _bool(nombre: str, defecto: bool) -> bool:
    valor = os.getenv(nombre)
    if valor is None:
        return defecto
    return valor.strip().lower() in {"1", "true", "si", "sí", "yes"}


@dataclass(frozen=True)
class Config:
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://where:where@localhost:54329/where"
    )
    # Identificarse honestamente. Si un medio bloquea este agente, se evalúa
    # caso a caso (y se documenta en fuentes.notas), no se disfraza el bot.
    user_agent: str = os.getenv(
        "USER_AGENT",
        "WHERE-Extractor/0.1 (proyecto academico; noticias Region Metropolitana)",
    )
    timeout_segundos: float = float(os.getenv("HTTP_TIMEOUT", "20"))
    # Pausa mínima entre dos peticiones al MISMO dominio.
    pausa_por_dominio: float = float(os.getenv("PAUSA_POR_DOMINIO", "2.0"))
    # Visitar la página de cada noticia nueva para leer URL canónica, fechas
    # y metadatos que el feed no trae.
    enriquecer_html: bool = _bool("ENRIQUECER_HTML", True)
    # Largo máximo del resumen guardado cuando el medio no permite contenido completo.
    max_largo_resumen: int = int(os.getenv("MAX_LARGO_RESUMEN", "1000"))


CONFIG = Config()
