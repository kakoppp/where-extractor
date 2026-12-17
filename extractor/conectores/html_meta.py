"""Lectura de metadatos de la página de una noticia (OpenGraph, JSON-LD,
<link rel=canonical>). Se usa para enriquecer noticias de RSS y como base
del conector de scraping."""

import json
from dataclasses import dataclass

from bs4 import BeautifulSoup

from extractor.fechas import desde_texto
from extractor.texto import strip_html


@dataclass
class MetadatosPagina:
    url_canonica: str | None = None
    titulo: str | None = None
    descripcion: str | None = None
    imagen_url: str | None = None
    autor: str | None = None
    publicado: str | None = None      # texto original, se parsea afuera
    modificado: str | None = None
    contenido: str | None = None


def _meta(soup: BeautifulSoup, *nombres: str) -> str | None:
    for nombre in nombres:
        tag = soup.find("meta", attrs={"property": nombre}) or soup.find("meta", attrs={"name": nombre})
        if tag and tag.get("content"):
            return tag["content"].strip()
        tag = soup.find(attrs={"itemprop": nombre})
        if tag:
            valor = tag.get("content") or tag.get("datetime")
            if valor:
                return valor.strip()
    return None


def _json_ld_articulo(soup: BeautifulSoup) -> dict:
    tipos = {"NewsArticle", "Article", "ReportageNewsArticle", "BlogPosting"}
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            datos = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        candidatos = datos if isinstance(datos, list) else datos.get("@graph", [datos])
        for c in candidatos:
            if not isinstance(c, dict):
                continue
            tipo = c.get("@type")
            tipo = tipo if isinstance(tipo, list) else [tipo]
            if tipos.intersection(t for t in tipo if isinstance(t, str)):
                return c
    return {}


def _autor(valor) -> str | None:
    if isinstance(valor, list) and valor:
        valor = valor[0]
    if isinstance(valor, dict):
        return valor.get("name")
    return valor if isinstance(valor, str) else None


def extraer_metadatos(html: str) -> MetadatosPagina:
    soup = BeautifulSoup(html, "html.parser")
    ld = _json_ld_articulo(soup)

    canonica = soup.find("link", rel="canonical")
    contenido = ld.get("articleBody")
    if not contenido:
        cuerpo = soup.find("article")
        if cuerpo:
            contenido = " ".join(p.get_text(" ", strip=True) for p in cuerpo.find_all("p"))

    titulo_tag = soup.find("title")
    return MetadatosPagina(
        url_canonica=canonica.get("href") if canonica else _meta(soup, "og:url"),
        titulo=_meta(soup, "og:title") or ld.get("headline") or (titulo_tag.get_text(strip=True) if titulo_tag else None),
        descripcion=_meta(soup, "og:description", "description") or ld.get("description"),
        imagen_url=_meta(soup, "og:image"),
        autor=_meta(soup, "author", "article:author") or _autor(ld.get("author")),
        publicado=_meta(soup, "article:published_time", "datePublished") or ld.get("datePublished"),
        modificado=_meta(soup, "article:modified_time", "dateModified") or ld.get("dateModified"),
        contenido=strip_html(contenido) or None,
    )


def fechas_de(meta: MetadatosPagina):
    return desde_texto(meta.publicado), desde_texto(meta.modificado)
