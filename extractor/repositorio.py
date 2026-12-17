"""Acceso a datos con SQL explícito (psycopg 3). El esquema vive en
supabase/migrations; aquí no se crean tablas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from extractor.config import CONFIG
from extractor.modelos import Canal


def conectar(url: str | None = None) -> psycopg.Connection:
    # prepare_threshold=None: compatible con el pooler de Supabase (modo transacción).
    return psycopg.connect(url or CONFIG.database_url, row_factory=dict_row, prepare_threshold=None)


@dataclass
class NoticiaExistente:
    id: str
    hash_contenido: str
    version_actual: int


class Repositorio:
    def __init__(self, conexion: psycopg.Connection):
        self.cx = conexion

    # -- fuentes y canales ---------------------------------------------
    def canales_activos(self) -> list[Canal]:
        filas = self.cx.execute(
            """
            select c.id::text, c.fuente_id::text, f.nombre as fuente_nombre, c.metodo, c.nombre,
                   c.url, c.configuracion, c.frecuencia_minutos, c.ultima_ejecucion,
                   f.permite_contenido_completo, f.permite_uso_imagen
              from fuente_canales c
              join fuentes f on f.id = c.fuente_id
             where c.activo and f.activo
             order by f.nombre, c.nombre
            """
        ).fetchall()
        return [Canal(**f) for f in filas]

    def todos_los_canales(self) -> list[dict]:
        return self.cx.execute(
            """
            select f.nombre as fuente, f.ambito, c.metodo, c.nombre, c.url, c.activo,
                   c.ultima_ejecucion,
                   (select e.estado from extracciones e where e.canal_id = c.id
                     order by e.fecha_inicio desc limit 1) as ultimo_estado
              from fuente_canales c join fuentes f on f.id = c.fuente_id
             order by f.nombre, c.nombre
            """
        ).fetchall()

    # -- extracciones ---------------------------------------------------
    def iniciar_extraccion(self, canal: Canal) -> str:
        fila = self.cx.execute(
            "insert into extracciones (fuente_id, canal_id, metodo) values (%s, %s, %s) returning id::text",
            (canal.fuente_id, canal.id, canal.metodo),
        ).fetchone()
        self.cx.commit()
        return fila["id"]

    def finalizar_extraccion(self, extraccion_id: str, canal_id: str, estado: str,
                             contadores: dict[str, int], error: str | None = None) -> None:
        self.cx.execute(
            """
            update extracciones
               set fecha_fin = now(), estado = %(estado)s, error = %(error)s,
                   items_obtenidos = %(obtenidos)s, items_nuevos = %(nuevos)s,
                   items_actualizados = %(actualizados)s, items_sin_cambios = %(sin_cambios)s,
                   items_descartados = %(descartados)s
             where id = %(id)s
            """,
            {"id": extraccion_id, "estado": estado, "error": error, **contadores},
        )
        self.cx.execute("update fuente_canales set ultima_ejecucion = now() where id = %s", (canal_id,))
        self.cx.commit()

    # -- noticias -------------------------------------------------------
    def buscar_noticia(self, url_canonica: str) -> NoticiaExistente | None:
        fila = self.cx.execute(
            "select id::text, hash_contenido, version_actual from noticias where url_canonica = %s",
            (url_canonica,),
        ).fetchone()
        return NoticiaExistente(**fila) if fila else None

    def existe_titulo_en_fuente(self, fuente_id: str, titulo: str) -> bool:
        """¿El mismo medio ya publicó una noticia con este título en otra URL?"""
        return self.cx.execute(
            "select 1 from noticias where fuente_id = %s and lower(titulo) = lower(%s) limit 1",
            (fuente_id, titulo),
        ).fetchone() is not None

    def insertar_noticia(self, datos: dict[str, Any]) -> str:
        datos = {**datos, "datos_crudos": Jsonb(datos.get("datos_crudos") or {})}
        fila = self.cx.execute(
            """
            insert into noticias (
                fuente_id, extraccion_id, metodo_extraccion, url_original, url_canonica,
                titulo, resumen, contenido, imagen_url, autor,
                fecha_publicacion, fecha_publicacion_origen, fecha_actualizacion,
                hash_contenido, estado, datos_crudos)
            values (
                %(fuente_id)s, %(extraccion_id)s, %(metodo_extraccion)s, %(url_original)s, %(url_canonica)s,
                %(titulo)s, %(resumen)s, %(contenido)s, %(imagen_url)s, %(autor)s,
                %(fecha_publicacion)s, %(fecha_publicacion_origen)s, %(fecha_actualizacion)s,
                %(hash_contenido)s, %(estado)s, %(datos_crudos)s)
            returning id::text
            """,
            datos,
        ).fetchone()
        noticia_id = fila["id"]
        self._insertar_version(noticia_id, 1, "original", datos)
        return noticia_id

    def registrar_cambio(self, existente: NoticiaExistente, tipo_cambio: str, datos: dict[str, Any]) -> None:
        """Guarda una nueva versión y actualiza la noticia. El estado pasa a
        'actualizada' o 'corregida' según el tipo de cambio (F10)."""
        version = existente.version_actual + 1
        self._insertar_version(existente.id, version, tipo_cambio, datos)
        self.cx.execute(
            """
            update noticias
               set titulo = %(titulo)s,
                   resumen = coalesce(%(resumen)s, resumen),
                   contenido = coalesce(%(contenido)s, contenido),
                   fecha_actualizacion = coalesce(%(fecha_actualizacion)s, fecha_actualizacion),
                   hash_contenido = %(hash_contenido)s, version_actual = %(version)s,
                   estado = %(estado)s, fecha_ultima_verificacion = now(),
                   procesado_en = null          -- volver a clasificar con el texto nuevo
             where id = %(id)s
            """,
            {**datos, "version": version, "id": existente.id,
             "estado": "corregida" if tipo_cambio == "correccion" else "actualizada"},
        )

    def marcar_verificada(self, noticia_id: str) -> None:
        self.cx.execute("update noticias set fecha_ultima_verificacion = now() where id = %s", (noticia_id,))

    def registrar_en_extraccion(self, extraccion_id: str, noticia_id: str, resultado: str) -> None:
        self.cx.execute(
            """insert into extraccion_noticias (extraccion_id, noticia_id, resultado)
               values (%s, %s, %s) on conflict do nothing""",
            (extraccion_id, noticia_id, resultado),
        )

    def _insertar_version(self, noticia_id: str, version: int, tipo: str, datos: dict[str, Any]) -> None:
        self.cx.execute(
            """
            insert into noticia_versiones (noticia_id, version, titulo, resumen, contenido, hash_contenido,
                                           fecha_publicacion, fecha_actualizacion, extraccion_id, tipo_cambio)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (noticia_id, version, datos["titulo"], datos.get("resumen"), datos.get("contenido"),
             datos["hash_contenido"], datos.get("fecha_publicacion"), datos.get("fecha_actualizacion"),
             datos.get("extraccion_id"), tipo),
        )

    # -- NLP ------------------------------------------------------------
    def comunas(self) -> list[dict]:
        return self.cx.execute(
            "select id::text, nombre, alias, nombre_ambiguo from comunas order by nombre"
        ).fetchall()

    def categorias(self) -> dict[str, str]:
        return {f["slug"]: f["id"] for f in self.cx.execute("select slug, id::text from categorias")}

    def noticias_por_procesar(self, limite: int) -> list[dict]:
        return self.cx.execute(
            """select id::text, titulo, resumen, contenido, fecha_publicacion from noticias
                where procesado_en is null order by fecha_extraccion limit %s""",
            (limite,),
        ).fetchall()

    def marcar_todo_para_reprocesar(self) -> None:
        """Para re-ejecutar el NLP cuando cambian las reglas o el modelo."""
        self.cx.execute("update noticias set procesado_en = null")
        self.cx.commit()

    def guardar_nlp(self, noticia_id: str, categorias: Iterable[dict], comunas: Iterable[dict],
                    fecha_evento=None, extra: dict | None = None) -> None:
        """Reemplaza los resultados AUTOMÁTICOS de la noticia. Las correcciones
        manuales (metodo = 'manual') nunca se pisan (F12)."""
        self.cx.execute("delete from noticia_categorias where noticia_id = %s and metodo <> 'manual'", (noticia_id,))
        self.cx.execute("delete from noticia_comunas where noticia_id = %s and metodo <> 'manual'", (noticia_id,))
        for c in categorias:
            self.cx.execute(
                """insert into noticia_categorias (noticia_id, categoria_id, confianza, metodo, evidencia)
                   values (%s, %s, %s, %s, %s) on conflict do nothing""",
                (noticia_id, c["categoria_id"], c["confianza"], c["metodo"], c["evidencia"]),
            )
        for g in comunas:
            self.cx.execute(
                """insert into noticia_comunas (noticia_id, comuna_id, tipo_relacion, lugar_especifico,
                                                confianza, evidencia, metodo)
                   values (%s, %s, %s, %s, %s, %s, %s) on conflict do nothing""",
                (noticia_id, g["comuna_id"], g["tipo_relacion"], g["lugar_especifico"],
                 g["confianza"], g["evidencia"], g["metodo"]),
            )
        if fecha_evento is not None:
            self.cx.execute(
                """update noticias set fecha_evento_estimada = %s, fecha_evento_precision = %s,
                          fecha_evento_evidencia = %s where id = %s""",
                (fecha_evento.fecha, fecha_evento.precision, fecha_evento.evidencia, noticia_id),
            )
        if extra:
            self.cx.execute(
                """update noticias set sentimiento = %(sentimiento)s, sentimiento_confianza = %(sentimiento_confianza)s,
                          sentimiento_metodo = %(sentimiento_metodo)s, fuentes_citadas = %(fuentes_citadas)s,
                          cifras = %(cifras)s where id = %(id)s""",
                {**extra, "cifras": Jsonb(extra.get("cifras") or {}), "id": noticia_id},
            )
        self.cx.execute("update noticias set procesado_en = now() where id = %s", (noticia_id,))

    # -- acontecimientos (Etapa 2) ------------------------------------------
    _SELECT_PUBLICACION = """
        select n.id::text, n.fuente_id::text, n.titulo,
               concat_ws(' ', n.resumen, n.contenido) as cuerpo,
               n.fecha_evento_estimada as fecha_evento,
               en.evento_id::text,
               coalesce((select array_agg(distinct nc.comuna_id::text) from noticia_comunas nc
                          where nc.noticia_id = n.id and nc.tipo_relacion = 'ocurrio_en' and not nc.rechazada), '{}') as comunas,
               coalesce((select array_agg(c.slug) from noticia_categorias x join categorias c on c.id = x.categoria_id
                          where x.noticia_id = n.id and not x.rechazada), '{}') as categorias
          from noticias n
          left join evento_noticias en on en.noticia_id = n.id
         where n.procesado_en is not null
    """

    def publicaciones_sin_evento(self) -> list[dict]:
        return self.cx.execute(self._SELECT_PUBLICACION + " and en.evento_id is null").fetchall()

    def publicaciones_con_evento(self, desde, hasta) -> list[dict]:
        return self.cx.execute(
            self._SELECT_PUBLICACION
            + " and en.evento_id is not null and n.fecha_evento_estimada between %s and %s",
            (desde, hasta),
        ).fetchall()

    def crear_evento(self, titulo: str) -> str:
        return self.cx.execute(
            "insert into eventos (titulo) values (%s) returning id::text", (titulo,)
        ).fetchone()["id"]

    def asignar_a_evento(self, evento_id: str, noticia_id: str, similitud: float | None,
                         metodo: str, detalle: dict) -> None:
        self.cx.execute(
            """insert into evento_noticias (evento_id, noticia_id, similitud, metodo, detalle)
               values (%s, %s, %s, %s, %s)""",
            (evento_id, noticia_id, round(similitud, 3) if similitud is not None else None, metodo, Jsonb(detalle)),
        )

    def eventos_de_noticias(self, noticia_ids: list[str]) -> list[str]:
        if not noticia_ids:
            return []
        filas = self.cx.execute(
            "select distinct evento_id::text from evento_noticias where noticia_id = any(%s::uuid[])",
            (noticia_ids,),
        ).fetchall()
        return [f["evento_id"] for f in filas]

    def miembros_evento(self, evento_id: str) -> list[dict]:
        return self.cx.execute(
            """select n.id::text, n.titulo, n.resumen, n.fuente_id::text,
                      n.fecha_evento_estimada, n.fecha_evento_precision, n.fecha_evento_evidencia,
                      (select array_agg(c.slug) from noticia_categorias x join categorias c on c.id = x.categoria_id
                        where x.noticia_id = n.id and not x.rechazada) as categorias
                 from evento_noticias en join noticias n on n.id = en.noticia_id
                where en.evento_id = %s
                order by coalesce(n.fecha_publicacion, n.fecha_extraccion)""",
            (evento_id,),
        ).fetchall()

    def actualizar_evento(self, evento_id: str, datos: dict) -> None:
        self.cx.execute(
            """update eventos set titulo = %(titulo)s, descripcion = %(descripcion)s,
                      tipo_evento = %(tipo_evento)s, fecha_evento = %(fecha_evento)s,
                      fecha_evento_precision = %(fecha_evento_precision)s,
                      fecha_evento_evidencia = %(fecha_evento_evidencia)s
                where id = %(id)s""",
            {**datos, "id": evento_id},
        )

    def consolidar_comunas_evento(self, evento_id: str, metodo: str) -> None:
        """Comunas del acontecimiento a partir de sus publicaciones. Por cada
        (comuna, relación) se toma la mayor confianza y se suma 0.05 por cada
        medio adicional que coincide (tope 0.95). Lo manual no se toca."""
        self.cx.execute("delete from evento_comunas where evento_id = %s and metodo <> 'manual'", (evento_id,))
        self.cx.execute(
            """
            insert into evento_comunas (evento_id, comuna_id, tipo_relacion, lugar_especifico, confianza, evidencia, metodo)
            select %(ev)s, nc.comuna_id, nc.tipo_relacion,
                   (array_agg(nc.lugar_especifico order by nc.confianza desc)
                        filter (where nc.lugar_especifico is not null))[1],
                   least(0.95, max(nc.confianza) + 0.05 * (count(distinct n.fuente_id) - 1)),
                   (array_agg(nc.evidencia order by nc.confianza desc))[1],
                   %(metodo)s
              from noticia_comunas nc
              join evento_noticias en on en.noticia_id = nc.noticia_id
              join noticias n on n.id = nc.noticia_id
             where en.evento_id = %(ev)s and not nc.rechazada and n.estado <> 'retirada'
             group by nc.comuna_id, nc.tipo_relacion
            on conflict do nothing
            """,
            {"ev": evento_id, "metodo": metodo},
        )

    # -- evaluación de acontecimientos (Etapa 3) -----------------------------
    def eventos_por_evaluar(self, todos: bool = False) -> list[str]:
        filtro = "" if todos else "where evaluado_en is null or evaluado_en < actualizado_en"
        return [f["id"] for f in self.cx.execute(f"select id::text from eventos {filtro}").fetchall()]

    def miembros_para_evaluar(self, evento_id: str) -> list[dict]:
        return self.cx.execute(
            """select n.id::text as noticia_id, n.fuente_id::text, f.grupo_editorial_id::text as grupo_id,
                      coalesce(g.verificado, false) as grupo_verificado, n.fuentes_citadas, n.cifras, n.estado,
                      n.titulo, n.resumen, n.contenido,
                      (select array_agg(c.slug) from noticia_categorias x join categorias c on c.id = x.categoria_id
                        where x.noticia_id = n.id and not x.rechazada) as categorias
                 from evento_noticias en
                 join noticias n on n.id = en.noticia_id
                 join fuentes f on f.id = n.fuente_id
                 left join grupos_editoriales g on g.id = f.grupo_editorial_id
                where en.evento_id = %s""",
            (evento_id,),
        ).fetchall()

    def territorio_evento(self, evento_id: str) -> tuple[int, bool]:
        """(comunas donde ocurrió o que afecta, ¿hay lugar específico?)"""
        fila = self.cx.execute(
            """select count(distinct comuna_id) as comunas, bool_or(lugar_especifico is not null) as lugar
                 from evento_comunas where evento_id = %s and not rechazada
                  and tipo_relacion in ('ocurrio_en', 'afectada')""",
            (evento_id,),
        ).fetchone()
        return fila["comunas"], bool(fila["lugar"])

    def guardar_evaluacion(self, evento_id: str, corroboracion, evaluacion) -> None:
        if corroboracion is not None:
            self.cx.execute("delete from corroboraciones where evento_id = %s and metodo <> 'manual'", (evento_id,))
            for f in corroboracion.filas:
                self.cx.execute(
                    """insert into corroboraciones (evento_id, fuente_id, noticia_id, tipo, fuente_original,
                                                    coincide, detalle, metodo)
                       values (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (evento_id, f.get("fuente_id"), f.get("noticia_id"), f["tipo"], f.get("fuente_original"),
                     f.get("coincide"), f.get("detalle"), corroboracion.detalle["metodo"]),
                )
            self.cx.execute(
                """update eventos set estado_corroboracion = %s, corroboracion_detalle = %s
                    where id = %s and not corroboracion_manual""",
                (corroboracion.estado, Jsonb(corroboracion.detalle), evento_id),
            )
        self.cx.execute(
            """update eventos set importancia = %s, gravedad = %s, alcance_territorial = %s,
                      personas_afectadas = %s, personas_afectadas_fuente = %s, importancia_detalle = %s
                where id = %s""",
            (evaluacion.importancia, evaluacion.gravedad, evaluacion.alcance_territorial,
             evaluacion.personas_afectadas, evaluacion.personas_afectadas_fuente,
             Jsonb(evaluacion.detalle), evento_id),
        )
        # evaluado_en al final: queda >= actualizado_en del trigger.
        self.cx.execute("update eventos set evaluado_en = clock_timestamp() where id = %s", (evento_id,))

    # -- verificación de retiradas (F10) --------------------------------------
    def noticias_para_verificar(self, dias: int, limite: int) -> list[dict]:
        return self.cx.execute(
            """select id::text, url_original, version_actual, titulo, resumen, contenido, hash_contenido,
                      fecha_publicacion, fecha_actualizacion
                 from noticias
                where estado <> 'retirada' and fecha_extraccion > now() - make_interval(days => %s)
                order by fecha_ultima_verificacion nulls first limit %s""",
            (dias, limite),
        ).fetchall()

    def marcar_retirada(self, noticia: dict, http_estado: int) -> None:
        version = noticia["version_actual"] + 1
        self._insertar_version(noticia["id"], version, "retiro", noticia)
        self.cx.execute(
            """update noticias set estado = 'retirada', retirada_en = now(), http_estado = %s,
                      version_actual = %s, fecha_ultima_verificacion = now() where id = %s""",
            (http_estado, version, noticia["id"]),
        )

    def registrar_verificacion(self, noticia_id: str, http_estado: int | None) -> None:
        self.cx.execute(
            "update noticias set http_estado = %s, fecha_ultima_verificacion = now() where id = %s",
            (http_estado, noticia_id),
        )

    def reiniciar_agrupacion(self) -> None:
        """Deshace la agrupación automática (para recalcular tras cambiar el
        algoritmo). Las asignaciones manuales y sus eventos se conservan."""
        self.cx.execute("delete from evento_noticias where metodo <> 'manual'")
        self.cx.execute("delete from eventos e where not exists (select 1 from evento_noticias en where en.evento_id = e.id)")
        self.cx.commit()

    def commit(self) -> None:
        self.cx.commit()

    def rollback(self) -> None:
        self.cx.rollback()
