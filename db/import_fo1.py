import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def main():
    db_folder = Path(__file__).resolve().parent
    csv_path = db_folder.parent / "data" / "raw" / "FO1.csv"
    schema = (db_folder / "schema.sql").read_text(encoding="utf-8")

    with csv_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        required_columns = {"fo1_deal_id", "global_id"}
        if not required_columns.issubset(reader.fieldnames or []):
            raise ValueError(f"В {csv_path.name} нужны столбцы fo1_deal_id и global_id")

        with closing(sqlite3.connect(db_folder / "deals.db")) as connection:
            connection.executescript(schema)
            added = 0

            with connection:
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
                        VALUES ('A', ?, ?, ?, ?, ?)
                        ON CONFLICT (source_system, file_name, sheet_name, row_number)
                        DO NOTHING
                        """,
                        (
                            csv_path.name,
                            reader.line_num,
                            row["fo1_deal_id"],
                            row["global_id"],
                            json.dumps(row, ensure_ascii=False),
                        ),
                    )
                    added += cursor.rowcount

                (total,) = connection.execute(
                    """
                    SELECT COUNT(*) FROM source_rows
                    WHERE source_system = 'A' AND file_name = ? AND sheet_name = ''
                    """,
                    (csv_path.name,),
                ).fetchone()

    print(f"{csv_path.name}: добавлено {added}, всего в базе {total}")


if __name__ == "__main__":
    main()
