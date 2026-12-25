FROM python:3.13-slim
# .env is in data/ with the database, so that one folder has everything there is to keep
ENV PYTHONUNBUFFERED=1 ENV_FILE=data/.env SITE_HOST=0.0.0.0
WORKDIR /bot
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# The bot can write in data/ and nowhere else
RUN mkdir -p data && chown 1000:1000 data
USER 1000:1000
STOPSIGNAL SIGINT
CMD ["python", "main.py"]
