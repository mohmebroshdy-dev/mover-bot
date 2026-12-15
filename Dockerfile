FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY mover_bot.py .
RUN mkdir -p /app/data
VOLUME ["/app/data"]

ENV DATA_DIR=/app/data
CMD ["python3", "mover_bot.py"]
