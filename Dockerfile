FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY app/ /app/

RUN useradd --system --uid 10001 runner
USER runner

EXPOSE 8787
CMD ["python", "service.py"]
