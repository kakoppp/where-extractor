from extractor.conectores.api import ConectorApi
from extractor.conectores.base import Conector
from extractor.conectores.rss import ConectorRss
from extractor.conectores.scraping import ConectorScraping

CONECTORES: dict[str, type[Conector]] = {
    "rss": ConectorRss,
    "api": ConectorApi,
    "scraping": ConectorScraping,
}


def conector_para(metodo: str, http) -> Conector:
    try:
        return CONECTORES[metodo](http)
    except KeyError:
        raise ValueError(f"Método de extracción desconocido: {metodo}") from None
