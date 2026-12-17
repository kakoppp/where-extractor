"""Estructuras de datos compartidas entre conectores, pipeline y repositorio."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Canal:
    """Un mecanismo de acceso (RSS, API o scraping) de una fuente."""
    id: str
    fuente_id: str
    fuente_nombre: str
    metodo: str                      # 'rss' | 'api' | 'scraping'
    nombre: str
    url: str
    configuracion: dict[str, Any] = field(default_factory=dict)
    frecuencia_minutos: int = 30
    ultima_ejecucion: datetime | None = None
    permite_contenido_completo: bool = False
    permite_uso_imagen: bool = False


@dataclass
class ArticuloCrudo:
    """Lo que entrega un conector, antes de normalizar y guardar."""
    url: str
    titulo: str
    resumen: str | None = None
    contenido: str | None = None
    imagen_url: str | None = None
    autor: str | None = None
    fecha_publicacion: datetime | None = None
    fecha_publicacion_origen: str = "desconocida"   # feed | metadatos_html | api | texto | desconocida
    fecha_actualizacion: datetime | None = None
    url_canonica_declarada: str | None = None        # <link rel="canonical"> si se leyó
    datos_crudos: dict[str, Any] = field(default_factory=dict)
