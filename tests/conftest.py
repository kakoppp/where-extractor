import re
from pathlib import Path

import pytest

from extractor.nlp.geografia import ComunaRef, DetectorGeografico

SEED = Path(__file__).parent.parent / "supabase" / "seed.sql"


def comunas_del_seed() -> list[ComunaRef]:
    """Lee las comunas directamente del seed.sql para que las pruebas usen
    exactamente los mismos datos que la base."""
    patron = re.compile(r"\('(\d{5})', '([^']+)',\s*'[^']+',\s*'\{([^}]*)\}', (true|false)\)")
    comunas = []
    for codigo, nombre, alias, ambigua in patron.findall(SEED.read_text(encoding="utf-8")):
        lista = [a.strip('"') for a in alias.split(",") if a]
        comunas.append(ComunaRef(id=codigo, nombre=nombre, alias=lista, ambigua=ambigua == "true"))
    return comunas


@pytest.fixture(scope="session")
def detector() -> DetectorGeografico:
    return DetectorGeografico(comunas_del_seed())
