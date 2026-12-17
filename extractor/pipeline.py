"""Orquestación de un ciclo de extracción (Etapa 1) y del procesamiento
NLP de las noticias pendientes (Etapa 2, versión por reglas)."""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from extractor.conectores import conector_para
from extractor.conectores.html_meta import extraer_metadatos, fechas_de
from extractor.config import CONFIG
from extractor.http import ClienteHttp, ErrorHttp
from extractor.modelos import ArticuloCrudo, Canal
from extractor.nlp import citas, corroboracion, fecha_evento, importancia, sentimiento
from extractor.nlp.agrupacion import METODO as METODO_AGRUPACION
from extractor.nlp.agrupacion import VENTANA_DIAS, Agrupador, Publicacion
from extractor.nlp.clasificacion import ClasificadorTematico
from extractor.nlp.geografia import DetectorGeografico
from extractor.repositorio import Repositorio
from extractor.texto import hash_contenido, limpiar_titulo, normalizar, recortar
from extractor.urls import canonicalizar_url

log = logging.getLogger(__name__)

_MARCAS_CORRECCION = re.compile(
    r"\b(fe de erratas|correccion|rectificacion|aclaracion|nota del editor|nota de la redaccion)\b"
)


@dataclass
class Contadores:
    obtenidos: int = 0
    nuevos: int = 0
    actualizados: int = 0
    sin_cambios: int = 0
    descartados: int = 0
    errores: list[str] = field(default_factory=list)

    def como_dict(self) -> dict[str, int]:
        return {k: v for k, v in self.__dict__.items() if k != "errores"}


# ---------------------------------------------------------------------
# Preparación de un artículo
# ---------------------------------------------------------------------
def enriquecer_desde_pagina(art: ArticuloCrudo, http: ClienteHttp) -> None:
    """Visita la página para completar lo que el feed no trae. Nunca pisa
    un dato que ya venía del feed, salvo la URL canónica declarada."""
    if not http.permitido(art.url):
        return
    try:
        respuesta = http.get(art.url, intentos=2)
    except ErrorHttp as e:
        art.datos_crudos["enriquecimiento_error"] = str(e)
        return
    meta = extraer_metadatos(respuesta.text)
    publicado, modificado = fechas_de(meta)

    art.url_canonica_declarada = meta.url_canonica or str(respuesta.url)
    if art.fecha_publicacion is None and publicado:
        art.fecha_publicacion = publicado
        art.fecha_publicacion_origen = "metadatos_html"
    if modificado and (art.fecha_publicacion is None or modificado > art.fecha_publicacion):
        art.fecha_actualizacion = art.fecha_actualizacion or modificado
    art.resumen = art.resumen or meta.descripcion
    art.contenido = art.contenido or meta.contenido
    art.imagen_url = art.imagen_url or meta.imagen_url
    art.autor = art.autor or meta.autor
    art.datos_crudos["pagina"] = {"publicado": meta.publicado, "modificado": meta.modificado}


def aplicar_politica_de_contenido(art: ArticuloCrudo, canal: Canal) -> None:
    """F1: sólo 'contenido o resumen permitido' e imagen cuando está autorizada."""
    if not canal.permite_contenido_completo:
        art.resumen = recortar(art.resumen or art.contenido, CONFIG.max_largo_resumen)
        art.contenido = None
    if not canal.permite_uso_imagen:
        art.imagen_url = None


def es_correccion(art: ArticuloCrudo) -> bool:
    return bool(_MARCAS_CORRECCION.search(normalizar(f"{art.titulo} {art.resumen or ''}")))


# ---------------------------------------------------------------------
# Ciclo de extracción
TOLERANCIA_PROGRAMACION = timedelta(minutes=3)


# ---------------------------------------------------------------------
class Extractor:
    def __init__(self, repo: Repositorio, http: ClienteHttp, enriquecer: bool = CONFIG.enriquecer_html):
        self.repo = repo
        self.http = http
        self.enriquecer = enriquecer

    def canal_pendiente(self, canal: Canal) -> bool:
        if canal.ultima_ejecucion is None:
            return True
        # Tolerancia: un programador (cron, GitHub Actions) que despierta cada
        # 15 min no debe saltarse un canal por llegar unos segundos antes.
        proxima = canal.ultima_ejecucion + timedelta(minutes=canal.frecuencia_minutos) - TOLERANCIA_PROGRAMACION
        return datetime.now(timezone.utc) >= proxima

    def ejecutar(self, forzar: bool = False) -> list[tuple[Canal, Contadores, str]]:
        resultados = []
        for canal in self.repo.canales_activos():
            if not forzar and not self.canal_pendiente(canal):
                continue
            resultados.append(self.extraer_canal(canal))
        return resultados

    def extraer_canal(self, canal: Canal) -> tuple[Canal, Contadores, str]:
        extraccion_id = self.repo.iniciar_extraccion(canal)
        cont = Contadores()
        log.info("→ %s / %s (%s)", canal.fuente_nombre, canal.nombre, canal.metodo)
        try:
            articulos = conector_para(canal.metodo, self.http).obtener(canal)
        except Exception as e:  # el canal completo falló
            log.error("   Falló %s: %s", canal.url, e)
            self.repo.rollback()
            self.repo.finalizar_extraccion(extraccion_id, canal.id, "fallida", cont.como_dict(), str(e))
            return canal, cont, "fallida"

        cont.obtenidos = len(articulos)
        for art in articulos:
            try:
                resultado = self.procesar_articulo(art, canal, extraccion_id)
                setattr(cont, resultado, getattr(cont, resultado) + 1)
                self.repo.commit()
            except Exception as e:
                self.repo.rollback()
                cont.descartados += 1
                cont.errores.append(f"{art.url}: {e}")
                log.warning("   Descartado %s: %s", art.url, e)

        estado = "parcial" if cont.errores else "exitosa"
        error = "\n".join(cont.errores[:20]) or None
        self.repo.finalizar_extraccion(extraccion_id, canal.id, estado, cont.como_dict(), error)
        log.info("   %s nuevas, %s actualizadas, %s sin cambios, %s descartadas",
                 cont.nuevos, cont.actualizados, cont.sin_cambios, cont.descartados)
        return canal, cont, estado

    def procesar_articulo(self, art: ArticuloCrudo, canal: Canal, extraccion_id: str) -> str:
        """Devuelve 'nuevos', 'actualizados' o 'sin_cambios'."""
        # La huella se calcula con lo que entrega el canal, ANTES de enriquecer:
        # así dos pasadas comparan lo mismo (la página sólo se visita la primera vez).
        art.titulo = limpiar_titulo(art.titulo)
        huella = hash_contenido(art.titulo, art.resumen, art.contenido)
        url_canonica = canonicalizar_url(art.url)
        existente = self.repo.buscar_noticia(url_canonica)

        if existente is None and self.enriquecer:
            enriquecer_desde_pagina(art, self.http)
            if art.url_canonica_declarada:
                url_canonica = canonicalizar_url(art.url_canonica_declarada)
                existente = self.repo.buscar_noticia(url_canonica)

        aplicar_politica_de_contenido(art, canal)
        datos = {
            "fuente_id": canal.fuente_id,
            "extraccion_id": extraccion_id,
            "metodo_extraccion": canal.metodo,
            "url_original": art.url,
            "url_canonica": url_canonica,
            "titulo": art.titulo,
            "resumen": art.resumen,
            "contenido": art.contenido,
            "imagen_url": art.imagen_url,
            "autor": art.autor,
            "fecha_publicacion": art.fecha_publicacion,
            "fecha_publicacion_origen": art.fecha_publicacion_origen,
            "fecha_actualizacion": art.fecha_actualizacion,
            "hash_contenido": huella,
            "datos_crudos": art.datos_crudos,
        }

        if existente is None:
            # Misma fuente, mismo título, otra URL: el medio volvió a publicarla (F10).
            republicada = self.repo.existe_titulo_en_fuente(canal.fuente_id, art.titulo)
            datos["estado"] = "republicada" if republicada else "activa"
            noticia_id = self.repo.insertar_noticia(datos)
            self.repo.registrar_en_extraccion(extraccion_id, noticia_id, "nueva")
            return "nuevos"

        if existente.hash_contenido == datos["hash_contenido"]:
            self.repo.marcar_verificada(existente.id)
            self.repo.registrar_en_extraccion(extraccion_id, existente.id, "sin_cambios")
            return "sin_cambios"

        # Mismo artículo (misma URL) con contenido distinto: NO es una noticia nueva (F10).
        tipo = "correccion" if es_correccion(art) else "actualizacion"
        self.repo.registrar_cambio(existente, tipo, datos)
        self.repo.registrar_en_extraccion(extraccion_id, existente.id, "actualizada")
        return "actualizados"


# ---------------------------------------------------------------------
# NLP (clasificación + geografía) sobre noticias pendientes
# ---------------------------------------------------------------------
def procesar_nlp(repo: Repositorio, lote: int = 200, reprocesar: bool = False) -> list[str]:
    """Clasificación, geografía y fecha del acontecimiento por publicación.
    Devuelve los ids procesados."""
    detector = DetectorGeografico.desde_filas(repo.comunas())
    clasificador = ClasificadorTematico(repo.categorias())
    if reprocesar:
        repo.marcar_todo_para_reprocesar()
    procesadas: list[str] = []
    while True:
        noticias = repo.noticias_por_procesar(lote)
        if not noticias:
            break
        for n in noticias:
            cuerpo = " ".join(p for p in (n["resumen"], n["contenido"]) if p)
            categorias = [c.como_fila() for c in clasificador.clasificar(n["titulo"], cuerpo)]
            comunas = [g.como_fila() for g in detector.detectar(n["titulo"], cuerpo)]
            texto = f"{n['titulo']}. {cuerpo}"
            fecha = fecha_evento.estimar(texto, n["fecha_publicacion"])
            tono = sentimiento.analizar(n["titulo"], cuerpo)
            extra = {
                "sentimiento": tono.tono, "sentimiento_confianza": tono.confianza,
                "sentimiento_metodo": sentimiento.METODO,
                "fuentes_citadas": citas.fuentes_citadas(texto), "cifras": citas.cifras(texto),
            }
            repo.guardar_nlp(n["id"], categorias, comunas, fecha, extra)
            procesadas.append(n["id"])
        repo.commit()
    return procesadas


# ---------------------------------------------------------------------
# Acontecimientos (Etapa 2)
# ---------------------------------------------------------------------
def _publicacion(fila: dict) -> Publicacion:
    return Publicacion(
        id=fila["id"], fuente_id=fila["fuente_id"], titulo=fila["titulo"], cuerpo=fila["cuerpo"] or "",
        fecha_evento=fila["fecha_evento"], comunas_ocurrio=set(fila["comunas"]),
        categorias=set(fila["categorias"]), evento_id=fila["evento_id"],
    )


def consolidar_evento(repo: Repositorio, evento_id: str) -> None:
    """Título, tipo, fecha y comunas del acontecimiento a partir de sus publicaciones."""
    miembros = repo.miembros_evento(evento_id)
    if not miembros:
        return
    primera = miembros[0]

    # Fecha: la exacta más repetida entre las publicaciones; si no hay, la
    # aproximada más temprana; si no, desconocida.
    exactas = Counter(m["fecha_evento_estimada"] for m in miembros
                      if m["fecha_evento_precision"] == "exacta" and m["fecha_evento_estimada"])
    if exactas:
        fecha = sorted(exactas.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        precision = "exacta"
    else:
        aproximadas = sorted(m["fecha_evento_estimada"] for m in miembros if m["fecha_evento_estimada"])
        fecha = aproximadas[0] if aproximadas else None
        precision = "aproximada" if fecha else "desconocida"
    evidencia = next((m["fecha_evento_evidencia"] for m in miembros
                      if m["fecha_evento_estimada"] == fecha and m["fecha_evento_precision"] == precision), None)

    temas = Counter(slug for m in miembros for slug in (m["categorias"] or []))
    repo.actualizar_evento(evento_id, {
        "titulo": limpiar_titulo(primera["titulo"]),
        "descripcion": primera["resumen"],
        "tipo_evento": temas.most_common(1)[0][0] if temas else None,
        "fecha_evento": fecha,
        "fecha_evento_precision": precision,
        "fecha_evento_evidencia": evidencia,
    })
    repo.consolidar_comunas_evento(evento_id, "consolidado_v1")


def agrupar_eventos(repo: Repositorio, reconsolidar: list[str] | None = None,
                    reagrupar: bool = False) -> dict[str, int]:
    """Asigna cada publicación sin acontecimiento a uno existente o nuevo.
    reconsolidar: ids de noticias cuyo acontecimiento debe recalcularse
    (p. ej. porque la noticia se actualizó)."""
    if reagrupar:
        repo.reiniciar_agrupacion()

    pendientes = [_publicacion(f) for f in repo.publicaciones_sin_evento()]
    tocados: set[str] = set(repo.eventos_de_noticias(reconsolidar or []))
    resumen = {"publicaciones": len(pendientes), "eventos_nuevos": 0, "agregadas_a_existentes": 0}

    if pendientes:
        fechas = [p.fecha_evento for p in pendientes if p.fecha_evento]
        existentes = []
        if fechas:
            margen = timedelta(days=VENTANA_DIAS)
            existentes = [_publicacion(f) for f in repo.publicaciones_con_evento(min(fechas) - margen,
                                                                                  max(fechas) + margen)]
        nombres = [c["nombre"] for c in repo.comunas()]
        agrupador = Agrupador(existentes + pendientes, nombres)

        nuevos: dict[str, str] = {}   # clave de grupo nuevo -> evento_id
        titulos = {p.id: p.titulo for p in pendientes}
        for d in agrupador.agrupar(existentes, pendientes):
            if d.evento_id:
                evento_id = d.evento_id
                resumen["agregadas_a_existentes"] += 1
            else:
                if d.grupo_nuevo not in nuevos:
                    nuevos[d.grupo_nuevo] = repo.crear_evento(titulos[d.grupo_nuevo])
                    resumen["eventos_nuevos"] += 1
                evento_id = nuevos[d.grupo_nuevo]
            repo.asignar_a_evento(evento_id, d.noticia_id, d.similitud, METODO_AGRUPACION, d.detalle)
            tocados.add(evento_id)

    for evento_id in tocados:
        consolidar_evento(repo, evento_id)
    repo.commit()
    resumen["eventos_recalculados"] = len(tocados)
    return resumen


# ---------------------------------------------------------------------
# Validación (Etapa 3)
# ---------------------------------------------------------------------
def evaluar_evento(repo: Repositorio, evento_id: str) -> str | None:
    """Corroboración + importancia/gravedad de un acontecimiento. Devuelve el
    estado de corroboración calculado."""
    filas = repo.miembros_para_evaluar(evento_id)
    if not filas:
        return None
    miembros = [
        corroboracion.Miembro(
            noticia_id=f["noticia_id"], fuente_id=f["fuente_id"], grupo_id=f["grupo_id"],
            grupo_verificado=f["grupo_verificado"], fuentes_citadas=list(f["fuentes_citadas"] or []),
            cifras=dict(f["cifras"] or {}), estado=f["estado"],
            desmiente=citas.tiene_desmentido(f"{f['titulo']} {f['resumen'] or ''}"),
        )
        for f in filas
    ]
    resultado = corroboracion.evaluar(miembros)

    texto = " ".join(f"{f['titulo']}. {f['resumen'] or ''} {f['contenido'] or ''}" for f in filas)
    temas = {s for f in filas for s in (f["categorias"] or [])}
    comunas, lugar = repo.territorio_evento(evento_id)
    evaluacion = importancia.evaluar(texto, temas, comunas, lugar)

    repo.guardar_evaluacion(evento_id, resultado, evaluacion)
    return resultado.estado


def evaluar_eventos(repo: Repositorio, todos: bool = False) -> dict[str, int]:
    conteo: Counter = Counter()
    for evento_id in repo.eventos_por_evaluar(todos=todos):
        conteo[evaluar_evento(repo, evento_id) or "sin_publicaciones"] += 1
    repo.commit()
    return dict(conteo)


def verificar_retiradas(repo: Repositorio, http: ClienteHttp, dias: int = 30, limite: int = 100) -> dict[str, int]:
    """F10: vuelve a consultar publicaciones recientes. 404/410 => retirada
    (se guarda una versión 'retiro' y se recalcula su acontecimiento)."""
    conteo = {"verificadas": 0, "retiradas": 0, "errores": 0}
    for n in repo.noticias_para_verificar(dias, limite):
        if not http.permitido(n["url_original"]):
            continue
        try:
            r = http.get(n["url_original"], intentos=1)
            repo.registrar_verificacion(n["id"], r.status_code)
        except ErrorHttp as e:
            if e.estado in (404, 410):
                repo.marcar_retirada(n, e.estado)
                for evento_id in repo.eventos_de_noticias([n["id"]]):
                    consolidar_evento(repo, evento_id)
                conteo["retiradas"] += 1
            else:
                repo.registrar_verificacion(n["id"], e.estado)
                conteo["errores"] += 1
        conteo["verificadas"] += 1
        repo.commit()
    return conteo
