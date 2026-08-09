FROM python:3.11-slim

# Ορίζουμε τον φάκελο εργασίας
WORKDIR /app

# Αντιγράφουμε τα requirements και τα κάνουμε install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN apt-get update && apt-get install -y fonts-dejavu-core

# Αντιγράφουμε όλο τον κώδικα του backend
COPY . .

# Ξεκινάμε το FastAPI
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]