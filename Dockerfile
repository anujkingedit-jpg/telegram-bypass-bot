FROM python:3.12-slim

LABEL org.opencontainers.image.title="telegram-bypass-bot" \
      org.opencontainers.image.description="Telegram link bypass & shortener bot (PyBypass + python-telegram-bot)"

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Dependencies first for better layer caching
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN mkdir -p data

# Web admin dashboard (set WEB_ADMIN_PASSWORD to activate; PaaS platforms
# get the injected $PORT automatically). The Dockerfile HEALTHCHECK still
# watches the bot heartbeat — the dashboard is optional, never critical.
EXPOSE 8080

# The bot touches data/heartbeat every 5 minutes (heartbeat_job);
# if it stops, the container is marked unhealthy so restart policies kick in.
HEALTHCHECK --interval=5m --timeout=15s --start-period=3m --retries=3 \
    CMD python -c "import os,time,sys; sys.exit(0 if time.time()-os.path.getmtime('data/heartbeat')<900 else 1)"

CMD ["python", "bot.py"]
