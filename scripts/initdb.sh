#!/bin/bash
# Aplica las migraciones en orden y luego el seed (sólo en el primer arranque).
set -e
for archivo in /supabase/migrations/*.sql; do
  echo "Migración: $archivo"
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$archivo"
done
echo "Seed: /supabase/seed.sql"
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /supabase/seed.sql
