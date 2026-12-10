FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt requirements-postgres.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-postgres.txt
COPY main.py db.py models.py security.py task.py bootstrap_render.py ./
COPY db/ ./db/
RUN useradd --system --uid 10001 api && mkdir /mailbox && chown api /mailbox
USER api
ENV MAILBOX_PATH=/mailbox
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
