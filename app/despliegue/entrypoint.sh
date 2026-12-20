#!/bin/sh
# Arranque del servicio web (igual que Gela): migra, junta estáticos, actualiza la tasa y lanza Gunicorn.
set -e
cd /app
python manage.py migrate --noinput
python manage.py collectstatic --noinput
echo "[web] tasa BCV al arrancar (si no hay red sigue igual)"
python manage.py actualizar_tasa || echo "[web] aviso: no se pudo actualizar la tasa ahora"
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers "${GUNICORN_WORKERS:-3}" --timeout "${GUNICORN_TIMEOUT:-60}"
