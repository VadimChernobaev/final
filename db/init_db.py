import sqlite3
from pathlib import Path

# Находим папку db, в которой лежит этот скрипт
db_folder = Path(__file__).resolve().parent
schema_path = db_folder / "schema.sql"
database_path = db_folder / "deals.db"

# Читаем команды создания таблиц
schema = schema_path.read_text(encoding="utf-8")

# Открываем базу. При первом запуске SQLite создаст файл deals.db
connection = sqlite3.connect(database_path)
try:
    connection.executescript(schema)

    # Спрашиваем у самой базы, какие таблицы в ней есть
    tables = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
    ).fetchall()

    print("Файл базы:", database_path)
    print("Таблицы:")
    for (name,) in tables:
        print(name)
finally:
    connection.close()
