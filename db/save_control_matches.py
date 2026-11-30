import csv
import sqlite3
from contextlib import closing
from pathlib import Path


GLOBAL_ID = "GID-8eb51edf"
SOURCES = {
    ("FO1", "f1_6785aabb"): ("A", "FO1.csv"),
    ("FO2", "f2_5785840a"): ("C", "FO2.csv"),
    ("BO1", "b1_f2_5785840a_0001"): ("B", "BO1.csv"),
}


def main():
    db_folder = Path(__file__).resolve().parent
    database = db_folder / "deals.db"
    links_path = db_folder.parent / "data" / "raw" / "result_links.csv"

    if not links_path.is_file():
        raise SystemExit("Сначала запусти matcher.py из папки data/raw.")
    if not database.is_file():
        raise SystemExit("Сначала запусти db/import_fo1.py.")

    with links_path.open(encoding="utf-8-sig", newline="") as source:
        control_links = [
            row for row in csv.DictReader(source)
            if (row["source_system"], row["local_deal_id"]) in SOURCES
        ]

    found = {(row["source_system"], row["local_deal_id"]) for row in control_links}
    if found != SOURCES.keys() or len(control_links) != len(SOURCES):
        raise SystemExit("В result_links.csv нужны три однозначные контрольные привязки.")
    if any(row["global_id"] != GLOBAL_ID for row in control_links):
        raise SystemExit(f"Ожидались три привязки к {GLOBAL_ID}.")

    added = 0
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=rw", uri=True)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            connection.execute(
                "INSERT INTO deals (global_id) VALUES (?) ON CONFLICT (global_id) DO NOTHING",
                (GLOBAL_ID,),
            )
            for link in control_links:
                local_id = link["local_deal_id"]
                system, file_name = SOURCES[(link["source_system"], local_id)]
                rows = connection.execute(
                    """
                    SELECT id FROM source_rows
                    WHERE source_system = ? AND file_name = ? AND local_id = ?
                    """,
                    (system, file_name, local_id),
                ).fetchall()
                if len(rows) != 1:
                    raise SystemExit(f"В базе должна быть одна строка {file_name} с ID {local_id}.")

                (source_row_id,) = rows[0]
                saved = connection.execute(
                    "SELECT global_id FROM matches WHERE source_row_id = ?",
                    (source_row_id,),
                ).fetchone()
                if saved is None:
                    connection.execute(
                        "INSERT INTO matches (source_row_id, global_id, reason) VALUES (?, ?, ?)",
                        (source_row_id, GLOBAL_ID, link["link_method"]),
                    )
                    added += 1
                elif saved[0] != GLOBAL_ID:
                    raise SystemExit(f"Запись {local_id} уже связана с {saved[0]}.")

            result = connection.execute(
                """
                SELECT s.file_name, s.row_number, s.local_id
                FROM matches AS m
                JOIN source_rows AS s ON s.id = m.source_row_id
                WHERE m.global_id = ?
                ORDER BY s.file_name, s.row_number
                """,
                (GLOBAL_ID,),
            ).fetchall()

    print(f"{GLOBAL_ID}: добавлено привязок {added}")
    for file_name, row_number, local_id in result:
        print(f"{file_name} | строка {row_number} | {local_id}")


if __name__ == "__main__":
    main()
