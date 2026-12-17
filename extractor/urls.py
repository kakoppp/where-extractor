"""Normalización de URLs: la misma noticia debe tener siempre la misma clave."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Parámetros de seguimiento que no cambian el contenido.
_PARAMETROS_TRACKING_PREFIJOS = ("utm_", "fbclid", "gclid", "mc_", "_ga", "ref", "amp")


def canonicalizar_url(url: str) -> str:
    """https, host en minúsculas, sin 'www.', sin fragmento, sin parámetros de
    tracking, sin barra final y sin sufijo /amp."""
    partes = urlsplit(url.strip())
    esquema = "https" if partes.scheme in ("http", "https", "") else partes.scheme
    host = partes.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host.endswith(":443") or host.endswith(":80"):
        host = host.rsplit(":", 1)[0]

    ruta = partes.path or "/"
    if ruta.endswith("/amp/") or ruta.endswith("/amp"):
        ruta = ruta[: ruta.rfind("/amp")] or "/"
    if len(ruta) > 1 and ruta.endswith("/"):
        ruta = ruta[:-1]

    parametros = [
        (k, v)
        for k, v in parse_qsl(partes.query, keep_blank_values=True)
        if not k.lower().startswith(_PARAMETROS_TRACKING_PREFIJOS)
    ]
    parametros.sort()
    return urlunsplit((esquema, host, ruta, urlencode(parametros), ""))


def dominio(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host
