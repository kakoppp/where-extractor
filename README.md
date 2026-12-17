# W.H.E.R.E — Extractor de noticias (fase 1)

Extrae noticias de medios nacionales, regionales y comunales, las relaciona con
las 52 comunas de la Región Metropolitana y las prepara para análisis, con
mecanismos explícitos para mitigar sesgos de cobertura, duplicación, falsa
corroboración, error geográfico y temporalidad.

Reemplaza a `santiagoCrimeDataExtractor`, que estaba centrado en delitos y
buscaba en Google News con términos de delito + nombres de comunas. Ese diseño
generaba sesgo de selección territorial y por eso no se reutilizó (ver
"Qué se rescató del proyecto anterior").

---

## Principios que guían el código

| Principio | Dónde se aplica |
|---|---|
| **Publicación ≠ acontecimiento.** Nunca se borran publicaciones "duplicadas" de otros medios: se agrupan en un evento. | `noticias` vs `eventos` / `evento_noticias` |
| **Mencionar una comuna ≠ que el hecho ocurra allí.** | `noticia_comunas.tipo_relacion` (ocurrio_en / afectada / relacionada / mencionada) + `confianza` + `evidencia` |
| **Nunca inventar fechas.** Sin fecha conocida → `null`, con `fecha_publicacion_origen`. | `extractor/fechas.py` |
| **Una actualización no es una noticia nueva.** | `noticia_versiones`, `estado`, `hash_contenido` |
| **Varios medios del mismo grupo no son corroboración independiente.** | `grupos_editoriales`, `corroboraciones.tipo` |
| **Ausencia de noticias ≠ ausencia de acontecimientos.** | vistas `v_cobertura_comuna`, `v_calidad_informativa_comuna` |
| **Todo resultado automático es auditable y corregible.** | columnas `metodo` / `evidencia`, tabla `revisiones`; lo `manual` nunca se pisa |

---

## Estado de las 12 funcionalidades

| N.º | Funcionalidad | Prioridad | Estado |
|---|---|---|---|
| 1 | Extracción multifuente | Obligatoria | ✅ RSS, API JSON genérica, scraping (news sitemap y portada). 8 canales activos verificados |
| 2 | Clasificación temática | Obligatoria | ✅ v1 por reglas, multi-etiqueta, con evidencia (`nlp/clasificacion.py`) |
| 3 | Identificación geográfica | Crítica | ✅ v1 por reglas: 4 relaciones, confianza, evidencia, lugar específico (`nlp/geografia.py`) |
| 4 | Deduplicación de noticias | Crítica | ✅ por URL canónica (mismo medio). Entre medios → ver 5 |
| 5 | Agrupación de acontecimientos | Crítica | ✅ v1 (`nlp/agrupacion.py`): texto TF-IDF + entidades + comuna + fecha + tema, con bloqueos y fusión por enlace promedio. Fecha del acontecimiento con precisión (`nlp/fecha_evento.py`) |
| 6 | Corroboración informativa | Crítica | ✅ v1 (`nlp/corroboracion.py`, `nlp/citas.py`): grupos editoriales independientes, fuente original citada, antecedente oficial, coincidencia de cifras, rectificaciones, desmentidos y retiros → alta / limitada / pendiente / contradictoria, con razones |
| 7 | Análisis de sentimiento | Complementaria | ✅ v1 por léxico (`nlp/sentimiento.py`), sólo por publicación: nunca se agrega por comuna |
| 8 | Evaluación de importancia | Complementaria | ✅ v1 (`nlp/importancia.py`): gravedad, alcance, personas afectadas documentadas, servicios básicos, relevancia pública. **No usa la cantidad de publicaciones** |
| 9 | Control de cobertura territorial | Crítica | ✅ `v_cobertura_comuna`, `v_cobertura_fuente`, `v_periodos_cobertura`, `v_calidad_informativa_comuna`. Falta sumar medios comunales |
| 10 | Detección de actualizaciones | Obligatoria | ✅ versiones, actualizada/corregida/republicada. `verificar` detecta retiradas (404/410) y guarda una versión `retiro` |
| 11 | Trazabilidad | Obligatoria | ✅ `extracciones`, `extraccion_noticias`, `datos_crudos`, `url_original` |
| 12 | Revisión humana | Obligatoria | ✅ `revisar` (CLI): comunas, categorías, mover publicaciones, fijar corroboración; todo queda en `revisiones` y nunca lo pisa el NLP. 🟡 falta interfaz web |

---

## Estructura

```
where-extractor/
├── supabase/
│   ├── migrations/            # Esquema (SQL versionado, compatible con Supabase CLI)
│   │   ├── 20261216000000_esquema_inicial.sql
│   │   ├── 20261216000100_vistas_cobertura.sql
│   │   ├── 20261216000200_etapa2_acontecimientos.sql
│   │   ├── 20261216000300_etapa3_validacion.sql
│   │   └── 20261216000400_etapa4_analitica.sql     # vistas analíticas y de calidad
│   └── seed.sql               # 52 comunas, 9 categorías, fuentes y canales
├── extractor/
│   ├── __main__.py            # CLI (ver Comandos)
│   ├── revision.py            # Revisión humana (F12)
│   ├── exportacion.py         # Conjuntos de datos CSV + metadata.json
│   ├── pipeline.py            # Orquestación: extraer → normalizar → versionar → NLP
│   ├── repositorio.py         # SQL (psycopg 3)
│   ├── conectores/            # rss.py, api.py, scraping.py, html_meta.py
│   ├── nlp/                   # geografia, clasificacion, fecha_evento, agrupacion,
│   │                          # citas, corroboracion, sentimiento, importancia
│   ├── http.py                # reintentos, pausa por dominio, robots.txt
│   ├── texto.py, urls.py, fechas.py
│   └── config.py
├── tests/                     # pytest (sin red ni base de datos)
├── docker-compose.yml         # Postgres local con migraciones + seed
└── scripts/initdb.sh
```

---

## Puesta en marcha

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python -m pytest
```

### Opción A — Postgres local con Docker (lo más rápido)

```powershell
docker compose up -d --wait
.\.venv\Scripts\python -m extractor ciclo
```

Para borrar todo y volver a aplicar migraciones + seed: `docker compose down -v`.

### Opción B — Supabase local (idéntico a producción)

```powershell
npx supabase init          # sólo la primera vez (crea supabase/config.toml)
npx supabase start
npx supabase db reset      # aplica migrations/ y seed.sql
```

En `.env`, usar `DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres`.

### Opción C — Supabase en la nube

```powershell
npx supabase link --project-ref <ref>
npx supabase db push --include-seed
```

O, sin la CLI de Supabase, con el workflow *Mantenimiento* de GitHub (ver
"Ejecución 24/7") o con `DATABASE_URL=... bash scripts/migrar.sh` donde haya `psql`.

⚠ Si el proyecto de Supabase ya tiene tablas creadas a partir del diagrama
anterior (`fuentes`, `noticias`, `eventos`…), `db push` va a chocar con ellas.
Revisar antes y decidir si se borran o se migran.

La conexión del extractor usa la *connection string* de Postgres (rol con
acceso directo). RLS queda activado sin políticas: la API pública de Supabase
no expone nada hasta que se definan políticas.

---

## Ejecución 24/7 (GitHub Actions)

El extractor corre en los servidores de GitHub, sin depender de un PC encendido:

| Workflow | Cuándo | Qué hace |
|---|---|---|
| `Extractor` (`.github/workflows/extractor.yml`) | cada 15 min | `ciclo`: extrae los canales a los que les toca (cada 30 min), NLP, agrupación, corroboración |
| `Mantenimiento` (`.github/workflows/mantenimiento.yml`) | al subir cambios en `supabase/`, o a mano | `scripts/migrar.sh`: aplica sólo las migraciones nuevas (registro en `where_meta.migraciones`); en una base vacía crea todo y carga el seed |
| `Mantenimiento` | diario, ~06:15 Chile | `verificar`: detecta publicaciones retiradas |

**Activarlo (una sola vez):**

1. En Supabase: botón **Connect** → *Session pooler* → copiar la URI y poner la
   contraseña. Debe ser el **pooler** (`…pooler.supabase.com`): la conexión
   directa `db.<ref>.supabase.co` sólo funciona por IPv6 y GitHub no lo tiene.
2. En GitHub: *Settings → Secrets and variables → Actions → New repository
   secret*, nombre `DATABASE_URL`, valor = esa URI.
3. *Actions → Mantenimiento → Run workflow*: crea las tablas en Supabase.
4. *Actions → Extractor → Run workflow* (marcar "forzar"): primera extracción.
   Desde ahí sigue sola.

**A tener en cuenta:**

- GitHub puede retrasar o saltarse ejecuciones programadas cuando tiene mucha
  carga. No se pierden noticias: los feeds y news sitemaps traen las últimas
  horas o días y el ciclo siguiente las recoge.
- En repositorios públicos GitHub **pausa los workflows programados tras 60
  días sin commits**; avisa por correo y se reactivan con un clic en *Actions*.
- Si un medio bloquea las IP de GitHub, sus canales aparecen como fallidos en
  `extracciones` y `python -m extractor fuentes`.
- Supabase gratuito pausa proyectos tras 7 días sin actividad; las
  ejecuciones cada 15 min lo mantienen activo. El límite gratuito es 500 MB:
  revisar el tamaño en el panel de Supabase cada cierto tiempo.
- No hace falta un servicio externo tipo cron-job.org: el horario lo da el
  propio GitHub (`schedule`). cron-job.org sólo serviría para despertar el
  workflow con más puntualidad, llamando a la API de GitHub con un token.

---

## Comandos

```powershell
python -m extractor ciclo                 # canales cuya frecuencia ya venció + NLP
python -m extractor ciclo --forzar        # todos los canales
python -m extractor daemon --intervalo 10 # continuo
python -m extractor nlp --reprocesar      # re-clasificar todo tras cambiar reglas
python -m extractor agrupar --reagrupar   # rehacer la agrupación automática (lo manual se conserva)
python -m extractor eventos               # acontecimientos con varias publicaciones, para revisar
python -m extractor evaluar --todos       # corroboración + importancia de todos los acontecimientos
python -m extractor verificar --dias 30   # detecta publicaciones retiradas (404/410)
python -m extractor fuentes               # estado de cada canal

# Revisión humana (todo queda registrado en `revisiones`)
python -m extractor revisar pendientes                     # lo que conviene revisar primero
python -m extractor revisar comuna <noticia_id> "Quinta Normal" ocurrio_en --quitar --motivo "..." --responsable "nombre"
python -m extractor revisar categoria <noticia_id> salud --motivo "..." --responsable "nombre"
python -m extractor revisar mover <noticia_id> [--a <evento_id>] --motivo "..." --responsable "nombre"
python -m extractor revisar corroboracion <evento_id> alta --motivo "..." --responsable "nombre"

# Análisis (Etapa 4)
python -m extractor calidad                # indicadores de calidad de datos
python -m extractor exportar --carpeta datos  # CSV + metadata.json con advertencias
python -m extractor probar https://www.theclinic.cl/feed/            # sin base de datos
python -m extractor probar URL --metodo scraping --config '{\"tipo\": \"news_sitemap\"}'
```

---

## Cómo agregar una fuente

1. `insert into fuentes (...)` con su `ambito` (nacional / regional / comunal) y `grupo_editorial_id`.
2. Si es local, registrar qué comunas declara cubrir en `fuente_comunas`.
3. Agregar uno o más `fuente_canales`:
   - **RSS**: `metodo='rss'`, `url` del feed.
   - **News sitemap**: `metodo='scraping'`, `configuracion='{"tipo":"news_sitemap"}'` (ver `Sitemap:` en el robots.txt del medio).
   - **Portada**: `metodo='scraping'`, `configuracion='{"selector_enlaces":"article h2 a"}'`.
   - **API**: `metodo='api'`, `configuracion` con `ruta_items` y `campos` (ver `conectores/api.py`). Las claves van como `"env:NOMBRE_VARIABLE"`, nunca en la base.
4. Probar primero con `python -m extractor probar ...`.
5. Si el medio permite republicar contenido completo o imágenes, marcar `permite_contenido_completo` / `permite_uso_imagen`. Por defecto sólo se guarda un resumen.

---

## Pendientes conocidos

- **Fuentes**: TVN/24 Horas, Chilevisión, Emol y ADN Radio no tienen mecanismo
  verificado; Radio Agricultura prohíbe leer su sitemap en robots.txt (canales
  inactivos con nota). **No hay medios regionales ni comunales todavía**: es el
  principal sesgo de cobertura abierto.
- **Clasificación v1**: en la primera prueba real, cerca de la mitad de las
  noticias quedó sin categoría (muchas sólo traen título, o no son de los 9
  temas). Es el comportamiento conservador esperado de las reglas; mejorarlo
  es trabajo del modelo de la Etapa 2.
- **Grupos editoriales**: cargados con `verificado = false`. Confirmar la
  propiedad de cada medio antes de usarla para calcular la corroboración.
- **Códigos CUT** de comunas: verificar contra la tabla oficial.
- **Etapa 2 (v1 hecha), límites conocidos**:
  - La similitud es léxica (TF-IDF + entidades). Falta sumar similitud
    semántica con embeddings: hoy une a veces notas que comparten vocabulario
    pero son hechos distintos (p. ej. dos alertas meteorológicas del mismo día).
  - Dos acontecimientos ya guardados nunca se fusionan solos: queda para
    revisión humana o `agrupar --reagrupar`.
  - En notas de anuncios, la fecha explícita a veces es un plazo y no el hecho.
  - Primera prueba real (295 publicaciones, 2026-12-16): 262 acontecimientos,
    22 con varias publicaciones; el IPoM del Banco Central reunió 6 medios y la
    captura del líder de "Los Pulpos" en Maipú, 4 medios en 1 acontecimiento.
- **Etapa 3 (v1 hecha), límites conocidos**:
  - La corroboración depende de `grupos_editoriales`, hoy **sin verificar**:
    la independencia editorial calculada es provisional.
  - Con sólo medios nacionales y casi todo hecho publicado por un medio, la
    mayoría queda `pendiente` (en la prueba: 3 alta, 30 limitada, 233
    pendiente). Es el resultado honesto, no un error.
  - Las cifras distintas entre medios pueden ser una actualización (el número
    de víctimas sube): por eso pasan a `pendiente` para revisión y no a
    `contradictoria`.
  - Sentimiento e importancia son por reglas; deben validarse con las
    revisiones humanas antes de usarse en análisis.
  - `verificar` necesita ejecutarse periódicamente (p. ej. una vez al día).
- **Etapa 4 (v1 hecha)**:
  - Las vistas cuentan **acontecimientos**, sólo donde el hecho *ocurrió*
    (confianza ≥ 0,5, sin rechazo humano), repartiendo el peso entre comunas, y
    excluyen los `contradictoria`. Las publicaciones van aparte, como cobertura.
  - `v_serie_semanal` (comuna × categoría × semana) trae ceros explícitos y
    columnas de cobertura para Machine Learning.
  - **Sesgo de supervivencia**: `v_periodos_cobertura` marca qué semanas tienen
    cobertura suficiente (≥6 días con extracción y ≥80% de fuentes). Hoy hay
    datos de un solo día: **ningún análisis temporal es representativo aún**.

---

## Qué se rescató del proyecto anterior

| De | A |
|---|---|
| `utils/text.strip_html` | `extractor/texto.py` |
| `fetch_feed` (reintentos ante 503) | `extractor/http.py` (generalizado a 429/5xx, con pausa por dominio) |
| `utils/dates.generate_time_windows` | `extractor/fechas.generar_ventanas` |
| Bucle del daemon con apagado limpio | `python -m extractor daemon` |
| `EXTRA_RSS_SOURCES` | `seed.sql` (se verificaron: 7 de 11 daban 404 y se reemplazaron) |
| Idea de `detectar_comuna` (descartar "Santiago" genérico) | `nlp/geografia.py`, ampliado a 4 relaciones |

Lo que **no** se reutilizó: las ~150 búsquedas por delito y comuna en Google
News (sesgo de selección), la deduplicación por título (borraba evidencia de
corroboración), la fecha de hoy como valor por defecto y la tabla única `articles`.
