#!/bin/sh
# Servicio «tareas» (igual que Gela): actualiza la tasa BCV cada TASA_CADA_MINUTOS (120 = 2 h).
cd /app
MIN="${TASA_CADA_MINUTOS:-120}"
while true; do
    python manage.py actualizar_tasa || echo "[tareas] aviso: falló actualizar_tasa"
    touch /tmp/tareas_vivo
    sleep $((MIN * 60))
done
