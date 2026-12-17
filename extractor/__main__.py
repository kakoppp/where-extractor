"""Línea de comandos.

    python -m extractor ciclo [--forzar] [--sin-nlp] [--sin-enriquecer]
    python -m extractor daemon [--intervalo 10]
    python -m extractor nlp [--reprocesar]
    python -m extractor agrupar [--reagrupar]
    python -m extractor eventos [--minimo 2]
    python -m extractor evaluar [--todos]
    python -m extractor verificar [--dias 30]
    python -m extractor revisar pendientes | comuna | categoria | mover | corroboracion
    python -m extractor calidad
    python -m extractor exportar [--carpeta datos]
    python -m extractor fuentes
    python -m extractor probar URL [--metodo rss|api|scraping]   (sin base de datos)
"""

import argparse
import logging
import signal
import sys
import time

from extractor.config import CONFIG
from extractor.http import ClienteHttp

log = logging.getLogger("extractor")


def _configurar_logs() -> None:
    # En Windows, con la salida redirigida, la consola usa cp1252 y caracteres
    # como "→" o tildes rompen el log: forzar UTF-8.
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler("extractor.log", encoding="utf-8")],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def cmd_ciclo(args) -> None:
    from extractor.pipeline import Extractor, agrupar_eventos, evaluar_eventos, procesar_nlp
    from extractor.repositorio import Repositorio, conectar

    with conectar() as cx, ClienteHttp() as http:
        repo = Repositorio(cx)
        enriquecer = CONFIG.enriquecer_html and not args.sin_enriquecer
        resultados = Extractor(repo, http, enriquecer=enriquecer).ejecutar(forzar=args.forzar)
        nuevas = sum(c.nuevos for _, c, _ in resultados)
        fallidos = [canal.nombre for canal, _, estado in resultados if estado == "fallida"]
        log.info("Ciclo: %d canales, %d noticias nuevas, %d canales fallidos %s",
                 len(resultados), nuevas, len(fallidos), fallidos or "")
        if not args.sin_nlp:
            procesadas = procesar_nlp(repo)
            log.info("NLP: %d noticias procesadas", len(procesadas))
            log.info("Acontecimientos: %s", agrupar_eventos(repo, reconsolidar=procesadas))
            log.info("Corroboración: %s", evaluar_eventos(repo))


def cmd_nlp(args) -> None:
    from extractor.pipeline import agrupar_eventos, evaluar_eventos, procesar_nlp
    from extractor.repositorio import Repositorio, conectar

    with conectar() as cx:
        repo = Repositorio(cx)
        procesadas = procesar_nlp(repo, reprocesar=args.reprocesar)
        log.info("NLP: %d noticias procesadas", len(procesadas))
        log.info("Acontecimientos: %s", agrupar_eventos(repo, reconsolidar=procesadas))
        log.info("Corroboración: %s", evaluar_eventos(repo, todos=args.reprocesar))


def cmd_evaluar(args) -> None:
    from extractor.pipeline import evaluar_eventos
    from extractor.repositorio import Repositorio, conectar

    with conectar() as cx:
        log.info("Corroboración: %s", evaluar_eventos(Repositorio(cx), todos=args.todos))


def cmd_verificar(args) -> None:
    from extractor.pipeline import evaluar_eventos, verificar_retiradas
    from extractor.repositorio import Repositorio, conectar

    with conectar() as cx, ClienteHttp() as http:
        repo = Repositorio(cx)
        log.info("Verificación: %s", verificar_retiradas(repo, http, dias=args.dias, limite=args.max))
        log.info("Corroboración: %s", evaluar_eventos(repo))


def cmd_revisar(args) -> None:
    from extractor import revision
    from extractor.repositorio import Repositorio, conectar

    with conectar() as cx:
        repo = Repositorio(cx)
        if args.accion == "pendientes":
            for seccion, filas in revision.pendientes(repo, args.n).items():
                print(f"\n== {seccion} ({len(filas)})")
                for f in filas:
                    print("  " + " | ".join(f"{k}={v}" for k, v in f.items()))
            return
        comunes = {"motivo": args.motivo, "responsable": args.responsable}
        if args.accion == "comuna":
            revision.corregir_comuna(repo, args.noticia, args.comuna, args.tipo, args.quitar, **comunes)
        elif args.accion == "categoria":
            revision.corregir_categoria(repo, args.noticia, args.categoria, args.quitar, **comunes)
        elif args.accion == "mover":
            destino = revision.mover_noticia(repo, args.noticia, args.a, **comunes)
            print(f"Publicación movida al acontecimiento {destino}")
        elif args.accion == "corroboracion":
            revision.fijar_corroboracion(repo, args.evento, args.estado, **comunes)
        log.info("Revisión registrada.")


def cmd_calidad(args) -> None:
    from extractor.repositorio import conectar

    with conectar() as cx:
        for clave, valor in cx.execute("select * from v_calidad_datos").fetchone().items():
            print(f"{clave:<36} {valor}")


def cmd_exportar(args) -> None:
    from pathlib import Path

    from extractor.exportacion import exportar
    from extractor.repositorio import conectar

    with conectar() as cx:
        meta = exportar(cx, Path(args.carpeta))
    for nombre, info in meta["conjuntos"].items():
        print(f"  {nombre:<28} {info['filas']:>7} filas")
    print("\nAdvertencias:")
    for aviso in meta["advertencias"]:
        print(f"  ⚠ {aviso}")
    print(f"\nExportado en {args.carpeta}/ (ver metadata.json)")


def cmd_agrupar(args) -> None:
    from extractor.pipeline import agrupar_eventos
    from extractor.repositorio import Repositorio, conectar

    with conectar() as cx:
        log.info("Acontecimientos: %s", agrupar_eventos(Repositorio(cx), reagrupar=args.reagrupar))


def cmd_eventos(args) -> None:
    """Muestra los acontecimientos con más publicaciones, para revisar la agrupación."""
    from extractor.repositorio import conectar

    with conectar() as cx:
        eventos = cx.execute(
            """select e.id, e.titulo, e.fecha_evento, e.fecha_evento_precision, e.tipo_evento,
                      count(*) as publicaciones, count(distinct n.fuente_id) as medios,
                      (select string_agg(c.nombre, ', ') from evento_comunas ec join comunas c on c.id = ec.comuna_id
                        where ec.evento_id = e.id and ec.tipo_relacion = 'ocurrio_en') as ocurrio_en
                 from eventos e join evento_noticias en on en.evento_id = e.id join noticias n on n.id = en.noticia_id
                group by e.id having count(*) >= %s
                order by count(*) desc, e.fecha_evento desc limit %s""",
            (args.minimo, args.n),
        ).fetchall()
        for e in eventos:
            print(f"\n■ {e['titulo']}\n  {e['publicaciones']} publicaciones · {e['medios']} medios · "
                  f"{e['fecha_evento'] or 'sin fecha'} ({e['fecha_evento_precision']}) · "
                  f"{e['tipo_evento'] or 'sin tema'} · ocurrió en: {e['ocurrio_en'] or '-'}")
            for p in cx.execute(
                """select f.nombre, n.titulo, en.similitud from evento_noticias en
                     join noticias n on n.id = en.noticia_id join fuentes f on f.id = n.fuente_id
                    where en.evento_id = %s order by en.similitud desc nulls first""", (e["id"],)):
                sim = f"{p['similitud']:.2f}" if p["similitud"] is not None else "base"
                print(f"    [{sim}] {p['nombre']}: {p['titulo']}")


def cmd_daemon(args) -> None:
    """Bucle continuo (heredado del daemonMain anterior). Cada canal respeta
    su propia frecuencia_minutos; el intervalo sólo define cada cuánto se revisa."""
    activo = {"si": True}

    def detener(*_):
        log.info("Señal recibida: se detiene al terminar el ciclo actual.")
        activo["si"] = False

    signal.signal(signal.SIGINT, detener)
    signal.signal(signal.SIGTERM, detener)

    while activo["si"]:
        inicio = time.monotonic()
        try:
            cmd_ciclo(argparse.Namespace(forzar=False, sin_nlp=False, sin_enriquecer=False))
        except Exception:
            log.exception("Error en el ciclo")
        espera = max(0.0, args.intervalo * 60 - (time.monotonic() - inicio))
        while espera > 0 and activo["si"]:
            time.sleep(min(2.0, espera))
            espera -= 2.0


def cmd_fuentes(args) -> None:
    from extractor.repositorio import Repositorio, conectar

    with conectar() as cx:
        for f in Repositorio(cx).todos_los_canales():
            marca = "✓" if f["activo"] else "·"
            print(f"{marca} {f['fuente']:<18} {f['ambito']:<9} {f['metodo']:<9} {f['nombre']:<10} "
                  f"{f['ultimo_estado'] or '-':<9} {f['url']}")


def cmd_probar(args) -> None:
    """Prueba un canal sin tocar la base de datos."""
    import json

    from extractor.conectores import conector_para
    from extractor.modelos import Canal
    from extractor.urls import canonicalizar_url

    canal = Canal(id="-", fuente_id="-", fuente_nombre="prueba", metodo=args.metodo, nombre="prueba",
                  url=args.url, configuracion=json.loads(args.config))
    with ClienteHttp() as http:
        articulos = conector_para(args.metodo, http).obtener(canal)
    print(f"{len(articulos)} artículos")
    for a in articulos[: args.n]:
        fecha = a.fecha_publicacion.isoformat() if a.fecha_publicacion else "SIN FECHA"
        print(f"- [{fecha} · {a.fecha_publicacion_origen}] {a.titulo}\n  {canonicalizar_url(a.url)}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="extractor", description="Extractor de noticias W.H.E.R.E")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("ciclo", help="Un ciclo de extracción + NLP")
    p.add_argument("--forzar", action="store_true", help="Ignora la frecuencia de cada canal")
    p.add_argument("--sin-nlp", action="store_true")
    p.add_argument("--sin-enriquecer", action="store_true", help="No visita la página de cada noticia")
    p.set_defaults(func=cmd_ciclo)

    p = sub.add_parser("daemon", help="Extracción continua")
    p.add_argument("--intervalo", type=int, default=10, help="Minutos entre revisiones")
    p.set_defaults(func=cmd_daemon)

    p = sub.add_parser("nlp", help="Clasificación y geografía de noticias pendientes")
    p.add_argument("--reprocesar", action="store_true", help="Reprocesa todas (si cambiaron las reglas)")
    p.set_defaults(func=cmd_nlp)

    p = sub.add_parser("agrupar", help="Agrupa publicaciones en acontecimientos")
    p.add_argument("--reagrupar", action="store_true", help="Rehace toda la agrupación automática")
    p.set_defaults(func=cmd_agrupar)

    p = sub.add_parser("eventos", help="Muestra acontecimientos con varias publicaciones")
    p.add_argument("--minimo", type=int, default=2, help="Mínimo de publicaciones")
    p.add_argument("-n", type=int, default=20)
    p.set_defaults(func=cmd_eventos)

    p = sub.add_parser("evaluar", help="Corroboración, importancia y gravedad de acontecimientos")
    p.add_argument("--todos", action="store_true", help="Reevalúa todos, no sólo los modificados")
    p.set_defaults(func=cmd_evaluar)

    p = sub.add_parser("verificar", help="Detecta publicaciones retiradas (404/410)")
    p.add_argument("--dias", type=int, default=30, help="Antigüedad máxima de lo que se verifica")
    p.add_argument("--max", type=int, default=100)
    p.set_defaults(func=cmd_verificar)

    p = sub.add_parser("revisar", help="Revisión humana de resultados automáticos")
    rsub = p.add_subparsers(dest="accion", required=True)
    r = rsub.add_parser("pendientes", help="Lo que conviene revisar primero")
    r.add_argument("-n", type=int, default=15)
    for nombre, ayuda in [("comuna", "Agrega o quita una comuna"), ("categoria", "Agrega o quita una categoría"),
                          ("mover", "Mueve una publicación a otro acontecimiento"),
                          ("corroboracion", "Fija el estado de corroboración")]:
        r = rsub.add_parser(nombre, help=ayuda)
        if nombre == "corroboracion":
            r.add_argument("evento")
            r.add_argument("estado", choices=["alta", "limitada", "pendiente", "contradictoria"])
        else:
            r.add_argument("noticia")
        if nombre == "comuna":
            r.add_argument("comuna", help="Nombre o código INE")
            r.add_argument("tipo", choices=["ocurrio_en", "mencionada", "afectada", "relacionada"])
        if nombre == "categoria":
            r.add_argument("categoria", help="slug, p. ej. seguridad")
        if nombre in ("comuna", "categoria"):
            r.add_argument("--quitar", action="store_true")
        if nombre == "mover":
            r.add_argument("--a", default=None, help="id del acontecimiento destino (sin --a: uno nuevo)")
        r.add_argument("--motivo", required=True)
        r.add_argument("--responsable", required=True)
    p.set_defaults(func=cmd_revisar)

    sub.add_parser("calidad", help="Indicadores de calidad de datos").set_defaults(func=cmd_calidad)

    p = sub.add_parser("exportar", help="Exporta conjuntos de datos (CSV + metadata.json)")
    p.add_argument("--carpeta", default="datos")
    p.set_defaults(func=cmd_exportar)

    sub.add_parser("fuentes", help="Lista fuentes y canales").set_defaults(func=cmd_fuentes)

    p = sub.add_parser("probar", help="Prueba un canal sin base de datos")
    p.add_argument("url")
    p.add_argument("--metodo", default="rss", choices=["rss", "api", "scraping"])
    p.add_argument("--config", default="{}", help="configuracion JSON del canal")
    p.add_argument("-n", type=int, default=10)
    p.set_defaults(func=cmd_probar)

    args = parser.parse_args()
    _configurar_logs()
    args.func(args)


if __name__ == "__main__":
    main()
