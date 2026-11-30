import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def import_csv(connection, csv_path, source_system, local_id_column):
    with csv_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if local_id_column not in (reader.fieldnames or []):
            raise ValueError(f"В {csv_path.name} нужен столбец {local_id_column}")

        added = 0
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(
                    f"{csv_path.name}, строка {reader.line_num}: "
                    "число значений не совпадает с заголовком"
                )

            cursor = connection.execute(
                """
                INSERT INTO source_rows (
                    source_system, file_name, row_number, local_id,
                    original_global_id, raw_data
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (source_system, file_name, sheet_name, row_number)
                DO NOTHING
                """,
                (
                    source_system,
                    csv_path.name,
                    reader.line_num,
                    row[local_id_column],
                    row.get("global_id"),
                    json.dumps(row, ensure_ascii=False),
                ),
            )
            added += cursor.rowcount

        (total,) = connection.execute(
            """
            SELECT COUNT(*) FROM source_rows
            WHERE source_system = ? AND file_name = ? AND sheet_name = ''
            """,
            (source_system, csv_path.name),
        ).fetchone()

    return added, total


def main():
    db_folder = Path(__file__).resolve().parent
    raw_folder = db_folder.parent / "data" / "raw"
    schema = (db_folder / "schema.sql").read_text(encoding="utf-8")
    sources = (
        ("FO1.csv", "A", "fo1_deal_id"),
        ("FO2.csv", "C", "fo2_deal_id"),
        ("BO1.csv", "B", "bo1_deal_id"),
        ("BO1_portfolio.csv", "B", "bo1_deal_id"),
        ("BO2.csv", "D", "bo2_deal_id"),
        ("BO2_cashflows.csv", "D", "bo2_deal_id"),
    )

    results = []
    with closing(sqlite3.connect(db_folder / "deals.db")) as connection:
        connection.executescript(schema)
        with connection:
            for file_name, source_system, local_id_column in sources:
                added, total = import_csv(
                    connection, raw_folder / file_name, source_system, local_id_column
                )
                results.append((file_name, added, total))

    for file_name, added, total in results:
        print(f"{file_name}: добавлено {added}, всего в базе {total}")


if __name__ == "__main__":
    main()
