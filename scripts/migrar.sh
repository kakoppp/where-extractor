#!/usr/bin/env bash
# Aplica las migraciones pendientes de supabase/migrations y, si la base está
# vacía, el seed. Registra lo aplicado en where_meta.migraciones (esquema que
# la API de Supabase no expone), así se puede ejecutar todas las veces que
# se quiera: sólo aplica lo nuevo.
#
#   DATABASE_URL=postgresql://... bash scripts/migrar.sh
#   SUPABASE_DIR=/ruta/a/supabase  (opcional, por defecto ./supabase)
set -euo pipefail

: "${DATABASE_URL:?Falta DATABASE_URL}"
DIR="${SUPABASE_DIR:-$(dirname "$0")/../supabase}"
PSQL=(psql "$DATABASE_URL" -X -q -v ON_ERROR_STOP=1)

"${PSQL[@]}" -c "create schema if not exists where_meta;
                 create table if not exists where_meta.migraciones (
                     nombre text primary key, aplicada_en timestamptz not null default now());"

registradas=$("${PSQL[@]}" -At -c "select count(*) from where_meta.migraciones")
esquema_existe=$("${PSQL[@]}" -At -c "select to_regclass('public.comunas') is not null")
if [ "$registradas" = "0" ] && [ "$esquema_existe" = "t" ]; then
    echo "ERROR: la base ya tiene el esquema pero no hay registro de migraciones."
    echo "Registra a mano las ya aplicadas en where_meta.migraciones antes de continuar."
    exit 1
fi

for archivo in "$DIR"/migrations/*.sql; do
    nombre=$(basename "$archivo")
    aplicada=$("${PSQL[@]}" -At -c "select 1 from where_meta.migraciones where nombre = '$nombre'")
    if [ -n "$aplicada" ]; then
        echo "  ya aplicada  $nombre"
        continue
    fi
    echo "  aplicando    $nombre"
    "${PSQL[@]}" -1 -f "$archivo" -c "insert into where_meta.migraciones (nombre) values ('$nombre')"
done

if [ "$("${PSQL[@]}" -At -c "select count(*) from comunas")" = "0" ]; then
    echo "  cargando     seed.sql"
    "${PSQL[@]}" -1 -f "$DIR/seed.sql"
fi
echo "Base al día."
