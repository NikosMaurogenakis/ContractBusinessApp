FROM python:3.11-slim

# We set the working directory to /app
WORKDIR /app

# We copy the requirements and install them
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN apt-get update && apt-get install -y fonts-dejavu-core

# We copy all the backend code
COPY . .

# We start the FastAPI
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]