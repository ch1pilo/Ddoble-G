# Facturas Doble G — Despliegue en el VPS de Gela

Facturas corre **en el mismo VPS que Gela**, con su propio compose (proyecto `facturas`) y reutiliza:

- el **MySQL 8.4 de Gela** (`gela-db-1`), con base propia `facturas_dobleg` y usuario propio `facturas_app` (solo con permisos sobre esa base);
- el **Caddy de Gela** (80/443), que recibe un bloque nuevo para `dobleg.somosgela.com`.

Contenedores de facturas: `facturas-web` (Gunicorn, 2 workers, puerto interno 8000, **sin publicar puertos**, límite 200 MB) y `facturas-tareas` (tasa BCV cada 120 min y al arrancar, límite 80 MB).

> Los servicios se llaman `facturas-web` y `facturas-tareas` (no `web`/`tareas`) a propósito: ambos compose comparten la red de Gela y un alias `web` chocaría con `gela-web`; Caddy repartiría peticiones de Gela hacia facturas.

Rutas en el VPS: código en `/opt/facturas/app`, respaldos en `/opt/facturas/respaldos`. Todo se hace como root o con `sudo`. Gela no se detiene en ningún paso (el único corte es el reinicio de 2-3 segundos de su Caddy en el paso 6).

## 0. Comprobaciones previas

```bash
free -m                                   # confirmar memoria libre (> ~350 MB)
docker ps --format '{{.Names}}'           # deben verse gela-db-1, gela-web-1, gela-caddy-1
docker network ls | grep gela             # nombre de la red de Gela; por defecto gela_gela
docker inspect gela-db-1 --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'   # confirma la red a la que está unida la BD
dig +short dobleg.somosgela.com           # debe mostrar la IP del VPS
```

Si la red **no** se llama `gela_gela`, poner su nombre en `RED_GELA` del `.env` (paso 3).

## 1. Crear la base y el usuario en `gela-db-1`

Generar la clave del usuario (guardarla, va en el `.env`):

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Entrar a MySQL como root (usa la clave que ya tiene el contenedor; no hay que conocerla):

```bash
docker exec -it gela-db-1 sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot'
```

Y ejecutar (cambiar `CLAVE_GENERADA`):

```sql
CREATE DATABASE facturas_dobleg CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'facturas_app'@'%' IDENTIFIED BY 'CLAVE_GENERADA';
GRANT ALL PRIVILEGES ON facturas_dobleg.* TO 'facturas_app'@'%';
FLUSH PRIVILEGES;
SHOW GRANTS FOR 'facturas_app'@'%';
EXIT;
```

`ALL` sobre `facturas_dobleg.*` es lo que Django necesita (migraciones y la base de pruebas no aplica en producción); el usuario no ve la base de Gela.

## 2. Copiar el código a `/opt/facturas/app`

Opción A (git, recomendada; la app queda en la subcarpeta `app/`, por eso se enlaza):

```bash
mkdir -p /opt/facturas && cd /opt/facturas
git clone https://github.com/ch1pilo/Ddoble-G.git repo
ln -s /opt/facturas/repo/app /opt/facturas/app
```

(Si el repo es privado, usar un token o clave de despliegue.) Actualizar luego con `cd /opt/facturas/repo && git pull`.

Opción B (tar desde tu PC, como Gela):

```bash
# en tu PC, dentro de la carpeta app/
tar --exclude=.venv --exclude=.env --exclude=media --exclude=logs --exclude=staticfiles --exclude=.git -czf facturas.tgz .
scp facturas.tgz usuario@IP-DEL-VPS:~/
# en el VPS
mkdir -p /opt/facturas/app && tar -xzf ~/facturas.tgz -C /opt/facturas/app
```

Carpetas de datos (el contenedor corre como uid 1000):

```bash
mkdir -p /opt/facturas/app/datos/staticfiles /opt/facturas/app/datos/media /opt/facturas/respaldos
chown -R 1000:1000 /opt/facturas/app/datos
```

> `datos/staticfiles` queda ignorado por git (`staticfiles/` está en `.gitignore`), así que no ensucia el repo en la opción A. Si se prefiere otra ruta, ponerla en `STATIC_DIR` del `.env` y usarla también en el paso 6.

## 3. Crear el `.env`

```bash
cd /opt/facturas/app
cp .env.prod.example .env
chmod 600 .env
```

Generar los secretos **en el VPS** y pegarlos en el `.env`:

```bash
python3 -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(60))"
python3 -c "import secrets; print('DB_PASSWORD=' + secrets.token_urlsafe(32))"   # o la del paso 1
nano .env     # SECRET_KEY y DB_PASSWORD (la misma del CREATE USER); revisar RED_GELA y DB_HOST
```

Valores sin comillas ni espacios. `DB_HOST=gela-db-1` (nombre del contenedor en la red compartida).

## 4. Construir y levantar

```bash
cd /opt/facturas/app
docker compose -p facturas -f docker-compose.prod.yml config -q       # valida el compose y las variables
docker compose -p facturas -f docker-compose.prod.yml up -d --build
docker compose -p facturas -f docker-compose.prod.yml ps
docker compose -p facturas -f docker-compose.prod.yml logs -f facturas-web   # esperar el arranque de Gunicorn; Ctrl+C
```

Mientras construye puede consumir bastante memoria y CPU: si el VPS va justo, construir fuera de horas de uso. `facturas-web` no espera a la BD: si no está lista el contenedor falla y se reinicia solo (`restart: unless-stopped`) hasta conectar.

## 5. Migrar, superusuario y datos iniciales

`facturas-web` ya ejecuta `migrate` y `collectstatic` al arrancar. Los datos iniciales (catálogos, tiendas, formas de pago y grupos) los crean las **migraciones**; no hay un comando de carga aparte. Solo falta el superusuario:

```bash
docker exec -it facturas-web python manage.py createsuperuser
docker exec facturas-web python manage.py actualizar_tasa      # opcional: tasa BCV ahora
```

Atajo equivalente: `docker compose -p facturas -f docker-compose.prod.yml exec facturas-web ...`.

## 6. Agregar el bloque a Caddy y recargar

Cambio mínimo en Gela: **un archivo nuevo** y **una línea de volumen** en su compose (igual que ya hace con `bot-static`). El Caddyfile de Gela **no se toca**: ya hace `import /etc/caddy/sitios/*.caddy`.

1. Copiar el bloque:
   ```bash
   cp /opt/facturas/app/despliegue/caddy-dobleg.caddy /opt/gela/app/despliegue/sitios/dobleg.caddy
   ```
2. En `/opt/gela/app/docker-compose.prod.yml`, servicio `caddy`, sección `volumes`, agregar una línea (ruta de `STATIC_DIR`):
   ```yaml
         - /opt/facturas/app/datos/staticfiles:/srv/facturas-static:ro   # estáticos de Facturas Doble G
         - /opt/facturas/app/datos/media:/srv/facturas-media:ro          # logo de la tienda (Facturas Doble G)
   ```
3. Hacer una copia del compose de Gela y validar:
   ```bash
   cd /opt/gela/app
   cp docker-compose.prod.yml docker-compose.prod.yml.bak-antes-facturas
   docker compose -f docker-compose.prod.yml config -q
   docker exec gela-caddy-1 caddy validate --config /etc/caddy/Caddyfile   # valida el Caddyfile + import actual
   ```
4. Aplicar. Como cambia un volumen, Caddy se **recrea** (corte de unos segundos; los certificados persisten en `caddy_data`). Gela web/db no se tocan:
   ```bash
   docker compose -f docker-compose.prod.yml up -d --no-deps caddy
   docker logs --tail 30 gela-caddy-1          # debe aparecer el certificado de dobleg.somosgela.com
   ```
5. Cambios futuros solo en `dobleg.caddy` **no** necesitan recrear: basta
   ```bash
   docker exec gela-caddy-1 caddy validate --config /etc/caddy/Caddyfile && docker exec gela-caddy-1 caddy reload --config /etc/caddy/Caddyfile
   ```

> Alternativa sin tocar el compose de Gela: agregar WhiteNoise a Facturas para que Django sirva sus estáticos (`whitenoise` **no** está en `requirements.txt`; habría que agregarlo y tocar `settings.py`). Se eligió el volumen por consistencia con Gela y para no sumar dependencias.

## 7. Cron de respaldo (03:15; Gela respalda a las 03:00)

```bash
chmod +x /opt/facturas/app/despliegue/respaldo.sh
sh /opt/facturas/app/despliegue/respaldo.sh && ls -lh /opt/facturas/respaldos      # prueba manual
( crontab -l 2>/dev/null; echo '15 3 * * * sh /opt/facturas/app/despliegue/respaldo.sh >> /opt/facturas/respaldos/respaldo.log 2>&1' ) | crontab -
crontab -l
```

Conserva 14 días (`RESPALDO_RETENCION_DIAS`). Copiar los respaldos fuera del VPS periódicamente (`scp`). Restaurar: `gunzip -c bd-AAAAMMDD-HHMMSS.sql.gz | docker exec -i -e MYSQL_PWD=<DB_PASSWORD> gela-db-1 mysql -ufacturas_app facturas_dobleg` (detener antes `facturas-web` y `facturas-tareas`).

## 8. Verificación

```bash
curl -I https://dobleg.somosgela.com/            # 200 o 302 a /entrar/, con certificado válido
curl -I https://dobleg.somosgela.com/static/     # /static/ responde desde Caddy (404 de listado es normal; probar un archivo real, p. ej. css)
curl -I https://somosgela.com/                   # Gela sigue respondiendo
docker stats --no-stream                          # facturas-web < 200 MB, facturas-tareas < 80 MB
free -m
docker compose -p facturas -f /opt/facturas/app/docker-compose.prod.yml ps   # healthy
docker exec facturas-web python manage.py check --deploy
```

Entrar a `https://dobleg.somosgela.com/admin/` o a la pantalla de entrada con el superusuario y comprobar estilos y la tasa. Si `facturas-web` se queda en `OOMKilled` (`docker inspect facturas-web --format '{{.State.OOMKilled}}'`), bajar a `GUNICORN_WORKERS=1` o subir `mem_limit`. Cuando todo funcione unos días, subir `SECURE_HSTS_SECONDS` a `31536000` (dejar `SECURE_HSTS_INCLUDE_SUBDOMAINS=False`: `somosgela.com` es otro sitio).

## 9. Cómo volver atrás (sin afectar a Gela)

```bash
# 1) Quitar facturas del Caddy de Gela
rm /opt/gela/app/despliegue/sitios/dobleg.caddy
cp /opt/gela/app/docker-compose.prod.yml.bak-antes-facturas /opt/gela/app/docker-compose.prod.yml
cd /opt/gela/app && docker compose -f docker-compose.prod.yml up -d --no-deps caddy

# 2) Apagar facturas (sin -v)
cd /opt/facturas/app && docker compose -p facturas -f docker-compose.prod.yml down

# 3) Quitar el cron
crontab -l | grep -v 'facturas/app/despliegue/respaldo.sh' | crontab -

# 4) (solo si se quiere borrar también los datos; respaldar antes con respaldo.sh)
docker exec -it gela-db-1 sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "DROP DATABASE facturas_dobleg; DROP USER '"'"'facturas_app'"'"'@'"'"'%'"'"';"'
```

Los pasos 1-3 no tocan la base ni el código de Gela. Comprobar al final `curl -I https://somosgela.com/`.

## Comandos útiles

```bash
docker compose -p facturas -f docker-compose.prod.yml logs --tail 100 facturas-web facturas-tareas
docker compose -p facturas -f docker-compose.prod.yml restart facturas-web
docker exec facturas-web tail -n 50 /app/logs/facturas-errores.log
```

Actualizar a una versión nueva: `git pull` (o copiar el código), `sh despliegue/respaldo.sh`, luego `docker compose -p facturas -f docker-compose.prod.yml up -d --build`. Las migraciones corren solas. **Nunca** `down -v`.
