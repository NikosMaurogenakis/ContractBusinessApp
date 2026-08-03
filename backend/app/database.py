import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Παίρνουμε τους κωδικούς από το περιβάλλον του Docker (ή βάζουμε τους default)
DB_USER = os.getenv("POSTGRES_USER", "fastsign_admin")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "super_secure_password_123")
DB_NAME = os.getenv("POSTGRES_DB", "fastsign_db")
DB_HOST = "db" # Το όνομα του database container στο docker-compose

SQLALCHEMY_DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:5432/{DB_NAME}"

# Φτιάχνουμε τον "κινητήρα" που μιλάει στη βάση
engine = create_engine(SQLALCHEMY_DATABASE_URL)

# Το SessionLocal είναι αυτό που θα μας δίνει πρόσβαση στη βάση για να κάνουμε εγγραφές
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Το Base είναι η βάση πάνω στην οποία θα χτίσουμε τα Models (Tables) μας
Base = declarative_base()

# Πρόσθεσε αυτό στο τέλος του app/database.py
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()