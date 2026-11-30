import sqlite3
from pathlib import Path

schema_path = Path(__file__).with_name("schema.sql")
connection = sqlite3.connect(":memory:")

try:
    connection.executescript(schema_path.read_text(encoding="utf-8"))

    # Одна сделка с известным Global ID
    connection.execute("INSERT INTO deals (global_id) VALUES ('G-500')")

    # Три строки, которые в нашем учебном примере относятся к этой сделке
    rows = [
        ("A", "FO1", 2, "FO-101", "G-500"),
        ("B", "BO1", 8, "BO-701", None),
        ("B", "BO1", 9, "BO-702", None),
    ]

    for row in rows:
        cursor = connection.execute(
            """
            INSERT INTO source_rows
                (source_system, file_name, row_number, local_id, original_global_id, raw_data)
            VALUES (?, ?, ?, ?, ?, '{}')
            """,
            row,
        )
        connection.execute(
            "INSERT INTO matches (source_row_id, global_id, reason) VALUES (?, ?, ?)",
            (cursor.lastrowid, "G-500", "Ручная привязка для учебного примера"),
        )

    # По Global ID находим все связанные исходные строки
    result = connection.execute("""
        SELECT m.global_id, s.file_name, s.row_number, s.local_id
        FROM matches AS m
        JOIN source_rows AS s ON s.id = m.source_row_id
        WHERE m.global_id = 'G-500'
        ORDER BY s.id
    """)

    for global_id, file_name, row_number, local_id in result:
        print(f"{global_id} | {file_name} | строка {row_number} | {local_id}")
finally:
    connection.close()
