FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY app /app/app

ENV IMMO360_STORAGE=/app/storage
EXPOSE 8000

CMD ["uvicorn", "app.main:APP", "--host", "0.0.0.0", "--port", "8000"]
