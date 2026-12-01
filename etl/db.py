import os

from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


BASE_DIR = Path(__file__).resolve().parents[1]

load_dotenv(BASE_DIR / ".env")


required_variables = [
    "DB_HOST",
    "DB_PORT",
    "DB_NAME",
    "DB_USER",
    "DB_PASSWORD"
]

missing_variables = [
    name
    for name in required_variables
    if not os.getenv(name)
]

if missing_variables:
    raise RuntimeError(
        "Отсутствуют переменные окружения: "
        + ", ".join(missing_variables)
    )


DATABASE_URL = URL.create(
    drivername="postgresql+psycopg",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST"),
    port=int(os.getenv("DB_PORT")),
    database=os.getenv("DB_NAME")
)


engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    echo=False
)


def test_connection():

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    current_database() AS database_name,
                    current_user AS username,
                    version() AS server_version
            """)
        ).mappings().one()

        print("Подключение успешно установлено")
        print("База данных:", result["database_name"])
        print("Пользователь:", result["username"])
        print("Версия сервера:", result["server_version"])

        schemas = connection.execute(
            text("""
                SELECT schema_name
                FROM information_schema.schemata
                WHERE schema_name IN (
                    'core',
                    'staging',
                    'system'
                )
                ORDER BY schema_name
            """)
        ).scalars().all()

        print("Доступные схемы:", ", ".join(schemas))

        table_count = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema IN (
                    'core',
                    'staging',
                    'system'
                )
                AND table_type = 'BASE TABLE'
            """)
        ).scalar_one()

        print("Доступных таблиц:", table_count)


if __name__ == "__main__":
    test_connection()