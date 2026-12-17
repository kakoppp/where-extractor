from abc import ABC, abstractmethod

from extractor.http import ClienteHttp
from extractor.modelos import ArticuloCrudo, Canal


class Conector(ABC):
    """Todos los mecanismos (RSS, API, scraping) entregan lo mismo: una lista
    de ArticuloCrudo. El resto del pipeline no sabe de dónde vino cada uno,
    salvo por el método que queda registrado."""

    def __init__(self, http: ClienteHttp):
        self.http = http

    @abstractmethod
    def obtener(self, canal: Canal) -> list[ArticuloCrudo]:
        ...
