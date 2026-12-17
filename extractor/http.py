"""Cliente HTTP con reintentos, pausa por dominio y respeto de robots.txt."""

import logging
import time
from urllib import robotparser
from urllib.parse import urlsplit

import httpx

from extractor.config import CONFIG
from extractor.urls import dominio

log = logging.getLogger(__name__)

_REINTENTAR = {429, 500, 502, 503, 504}


class ErrorHttp(Exception):
    def __init__(self, url: str, estado: int | None, mensaje: str = ""):
        super().__init__(f"{estado or 'sin respuesta'} en {url} {mensaje}".strip())
        self.url = url
        self.estado = estado


class ClienteHttp:
    def __init__(self, config=CONFIG):
        self.config = config
        self._cliente = httpx.Client(
            headers={
                "User-Agent": config.user_agent,
                "Accept-Language": "es-CL,es;q=0.9",
            },
            timeout=config.timeout_segundos,
            follow_redirects=True,
        )
        self._ultimo_acceso: dict[str, float] = {}
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}

    def cerrar(self) -> None:
        self._cliente.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cerrar()

    # -- cortesía -------------------------------------------------------
    def _esperar_turno(self, url: str) -> None:
        dom = dominio(url)
        transcurrido = time.monotonic() - self._ultimo_acceso.get(dom, 0.0)
        if transcurrido < self.config.pausa_por_dominio:
            time.sleep(self.config.pausa_por_dominio - transcurrido)
        self._ultimo_acceso[dom] = time.monotonic()

    def permitido(self, url: str) -> bool:
        """¿robots.txt permite leer esta URL? Si robots.txt no se puede leer,
        se asume permitido (comportamiento estándar)."""
        partes = urlsplit(url)
        base = f"{partes.scheme}://{partes.netloc}"
        if base not in self._robots:
            parser = robotparser.RobotFileParser()
            try:
                self._esperar_turno(base)
                r = self._cliente.get(base + "/robots.txt")
                parser.parse(r.text.splitlines() if r.status_code == 200 else [])
                self._robots[base] = parser
            except httpx.HTTPError:
                self._robots[base] = None
        parser = self._robots[base]
        return True if parser is None else parser.can_fetch(self.config.user_agent, url)

    # -- peticiones -----------------------------------------------------
    def get(self, url: str, intentos: int = 3, **kwargs) -> httpx.Response:
        """GET con reintentos ante 429/5xx (lógica heredada del fetch_feed anterior)."""
        ultimo_error: Exception | None = None
        for intento in range(intentos):
            self._esperar_turno(url)
            try:
                r = self._cliente.get(url, **kwargs)
            except httpx.HTTPError as e:
                ultimo_error = e
                log.warning("Error de red en %s (intento %d): %s", url, intento + 1, e)
            else:
                if r.status_code < 400:
                    return r
                if r.status_code not in _REINTENTAR:
                    raise ErrorHttp(url, r.status_code)
                ultimo_error = ErrorHttp(url, r.status_code)
                log.warning("%s en %s, reintentando (intento %d)", r.status_code, url, intento + 1)
            time.sleep(5 * (intento + 1))
        if isinstance(ultimo_error, ErrorHttp):
            raise ultimo_error
        raise ErrorHttp(url, None, str(ultimo_error))
