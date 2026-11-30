import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path


def main():
    database = Path(__file__).resolve().with_name("deals.db")
    if not database.is_file():
        raise SystemExit("Сначала запусти import_fo1.py, чтобы создать и заполнить базу.")

    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
        rows = connection.execute(
            """
            SELECT file_name, local_id, original_global_id, raw_data
            FROM source_rows
            WHERE (source_system, file_name, local_id) IN (
                ('A', 'FO1.csv', 'f1_6785aabb'),
                ('C', 'FO2.csv', 'f2_5785840a')
            )
            ORDER BY source_system
            """
        ).fetchall()

    if [row[0] for row in rows] != ["FO1.csv", "FO2.csv"]:
        raise SystemExit("В базе должна быть ровно одна контрольная запись из каждой выгрузки.")

    fo1, fo2 = rows
    if json.loads(fo1[3])["fo2_ref_id"] != fo2[1] or json.loads(fo2[3])["fo1_deal_id"] != fo1[1]:
        raise SystemExit("Взаимные ссылки контрольной пары не совпали.")

    normalized_ids = []
    for file_name, local_id, original_id, _ in rows:
        print(f"{file_name} | {local_id} | {original_id}")
        normalized_ids.append(re.sub(r"^gid[-:]", "GID-", original_id or "", flags=re.IGNORECASE))

    expected = "GID-8eb51edf"
    if normalized_ids != [expected, expected]:
        raise SystemExit(f"Ожидался общий Global ID {expected}, получено {normalized_ids}")

    print(f"Контрольная пара совпала: {expected}")


if __name__ == "__main__":
    main()
