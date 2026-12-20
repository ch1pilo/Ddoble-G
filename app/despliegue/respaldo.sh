#!/bin/sh
# Respaldo de la base facturas_dobleg: mysqldump dentro del contenedor MySQL de Gela, comprimido,
# con retención. Se corre desde el HOST (cron, como root). Lee el .env de /opt/facturas/app.
#   Uso:  sh /opt/facturas/app/despliegue/respaldo.sh
set -eu
APP_DIR="${APP_DIR:-/opt/facturas/app}"
ENV_FILE="$APP_DIR/.env"

leer() { grep -E "^$1=" "$ENV_FILE" | head -n1 | cut -d= -f2-; }

DB_NAME="$(leer DB_NAME)"; DB_USER="$(leer DB_USER)"; DB_PASSWORD="$(leer DB_PASSWORD)"
CONTENEDOR="$(leer CONTENEDOR_DB)"; DESTINO="$(leer RESPALDOS_DIR)"; RETENCION="$(leer RESPALDO_RETENCION_DIAS)"
CONTENEDOR="${CONTENEDOR:-gela-db-1}"; DESTINO="${DESTINO:-/opt/facturas/respaldos}"
RETENCION="${RETENCION:-14}"; DB_NAME="${DB_NAME:-facturas_dobleg}"; DB_USER="${DB_USER:-facturas_app}"
[ -n "$DB_PASSWORD" ] || { echo "[respaldo] Falta DB_PASSWORD en $ENV_FILE" >&2; exit 1; }

sello="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DESTINO"
archivo="$DESTINO/bd-$sello.sql.gz"

echo "[respaldo] $sello: volcando $DB_NAME desde $CONTENEDOR..."
# Dos pasos (sin pipe): así, si mysqldump falla, el estado de salida lo detecta (sh no tiene pipefail).
if docker exec -e MYSQL_PWD="$DB_PASSWORD" "$CONTENEDOR" \
        mysqldump -u"$DB_USER" --single-transaction --no-tablespaces --routines \
        --default-character-set=utf8mb4 "$DB_NAME" > "$archivo.sql.tmp" \
   && gzip -c "$archivo.sql.tmp" > "$archivo.tmp" && gzip -t "$archivo.tmp"; then
    rm -f "$archivo.sql.tmp"
    mv "$archivo.tmp" "$archivo"
else
    rm -f "$archivo.sql.tmp" "$archivo.tmp"
    echo "[respaldo] ERROR en mysqldump" >&2
    exit 1
fi

find "$DESTINO" -maxdepth 1 -name 'bd-*.sql.gz' -mtime +"$RETENCION" -print -delete
echo "[respaldo] listo: $archivo"
