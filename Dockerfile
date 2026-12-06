FROM python:3.12.8-slim
ENV PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY tests ./tests
# One command: runs the full 50-client / 2-year simulation (~3 s) and prints the report.
CMD ["python", "-m", "apms"]
