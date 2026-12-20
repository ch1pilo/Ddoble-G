# Facturas Doble G — imagen de producción (Django + Gunicorn). Python 3.14, igual que Gela.
# Etapa 1: compila las ruedas (mysqlclient necesita compilador).
FROM python:3.14-slim AS construir
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential pkg-config default-libmysqlclient-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /wheels
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

# Etapa 2: imagen final, sin compiladores y con usuario no root.
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libmariadb3 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=construir /wheels /wheels
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-index --find-links=/wheels -r /tmp/requirements.txt && rm -rf /wheels /tmp/requirements.txt

RUN useradd --create-home --uid 1000 facturas
WORKDIR /app
COPY --chown=facturas:facturas . /app
# staticfiles es un montaje en producción (collectstatic lo llena al arrancar, en entrypoint.sh).
RUN mkdir -p /app/staticfiles /app/logs && chown -R facturas:facturas /app/staticfiles /app/logs
USER facturas
EXPOSE 8000
CMD ["sh", "/app/despliegue/entrypoint.sh"]
