FROM python:3.11-slim

WORKDIR /service

# Dépendances système minimales
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Code source
COPY . .

# Dossiers persistants (montés en volume en prod)
RUN mkdir -p data models

# Variables d'environnement par défaut (surchargées par .env ou Docker Compose)
ENV PYTHONUNBUFFERED=1

# Étape 1 : entraîner  →  python scripts/train.py
# Étape 2 : démarrer   →  python main.py
CMD ["python", "main.py"]
