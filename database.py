import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# На хостинге задайте переменную окружения DATABASE_URL (строка подключения от облачного PostgreSQL).
# Локально по умолчанию используется ваша локальная БД.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:1234@localhost:5432/history_quest_db"
)

# Некоторые хостинги (Render, Railway, Heroku и др.) выдают строку с префиксом postgres://
# SQLAlchemy 2.x требует postgresql://
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
