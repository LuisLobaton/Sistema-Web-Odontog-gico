FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements-postgres.txt requirements-sqs.txt requirements-runtime.txt ./
RUN pip install --no-cache-dir -r requirements-postgres.txt -r requirements-sqs.txt -r requirements-runtime.txt \
    && groupadd --gid 10001 odontologia \
    && useradd --uid 10001 --gid odontologia --no-create-home --shell /usr/sbin/nologin odontologia

COPY backend ./backend
USER 10001:10001
EXPOSE 8000

ENTRYPOINT ["python", "-m", "backend"]
CMD ["serve", "--host", "0.0.0.0", "--server", "waitress"]
