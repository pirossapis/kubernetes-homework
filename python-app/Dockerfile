FROM python:3.12-slim

# Azonnali logolás (kubectl logs), nincs .pyc fájl
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_MODE=server

WORKDIR /app

# Függőségek külön rétegben (gyorsabb újraépítés)
COPY requirements.txt .
RUN pip install -r requirements.txt

# Alkalmazás forráskódja
COPY app.py .

# Nem root felhasználó
RUN useradd --uid 1000 --no-create-home appuser
USER 1000

EXPOSE 5000

# Exec forma: a Python lesz a PID 1, így megkapja a SIGTERM-et.
# A működési módot az APP_MODE környezeti változó választja ki (server | load-generator).
CMD ["python", "app.py"]
