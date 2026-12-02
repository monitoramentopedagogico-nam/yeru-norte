FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY manage.py ./
COPY config/ ./config/
COPY gestao/ ./gestao/
COPY dist/ ./dist/

RUN python manage.py collectstatic --noinput

ENV DJANGO_DEBUG=0 \
    DJANGO_BEHIND_HTTPS_PROXY=1 \
    DJANGO_HSTS_SECONDS=300
EXPOSE 8000

CMD ["sh", "-ec", ": \"${DJANGO_POSTGRES_DB:?Defina DJANGO_POSTGRES_DB}\"; python manage.py migrate --noinput; exec gunicorn config.wsgi:application --bind 0.0.0.0:8000"]
