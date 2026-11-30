import csv
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from import_matches import SOURCES


REQUIRED_COLUMNS = {"source_system", "local_deal_id", "reason"}


def main():
    db_folder = Path(__file__).resolve().parent
    database = db_folder / "deals.db"
    report = db_folder.parent / "data" / "raw" / "result_anomalies.csv"
    if not database.is_file():
        raise SystemExit("Сначала запусти db/import_fo1.py.")
    if not report.is_file():
        raise SystemExit("Сначала запусти matcher.py из папки data/raw.")

    anomaly_sources = {**SOURCES, "FO1 / Cross-System": SOURCES["FO1"]}
    added = 0
    already_saved = 0
    skipped = []
    with report.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        fields = reader.fieldnames or []
        # При пустом списке аномалий pandas может записать CSV без заголовка.
        if not fields:
            print("В отчёте нет аномалий.")
            return
        missing_columns = REQUIRED_COLUMNS.difference(fields)
        if missing_columns:
            raise SystemExit(f"В {report.name} отсутствуют столбцы: {', '.join(sorted(missing_columns))}")

        with closing(sqlite3.connect(f"{database.as_uri()}?mode=rw", uri=True)) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            with connection:
                source_index = defaultdict(list)
                for row_id, system, file_name, local_id in connection.execute(
                    "SELECT id, source_system, file_name, local_id FROM source_rows WHERE sheet_name = ''"
                ):
                    source_index[system, file_name, local_id].append(row_id)
                saved = set(connection.execute("SELECT source_row_id, reason FROM anomalies"))

                for row in reader:
                    if None in row or None in row.values():
                        raise SystemExit(f"{report.name}, строка {reader.line_num}: неверное число полей.")

                    system = row["source_system"].strip()
                    local_id = row["local_deal_id"]
                    reason = row["reason"].strip()
                    label = f"Строка {reader.line_num}, {system} / {local_id}"
                    if system not in anomaly_sources or not local_id.strip() or not reason:
                        skipped.append(f"{label}: неизвестная система или пустой ID/причина.")
                        continue

                    source_system, file_name = anomaly_sources[system]
                    row_ids = source_index[source_system, file_name, local_id]
                    if len(row_ids) != 1:
                        skipped.append(f"{label}: найдено исходных строк — {len(row_ids)}.")
                        continue

                    (row_id,) = row_ids
                    key = (row_id, reason)
                    if key in saved:
                        already_saved += 1
                        continue

                    connection.execute(
                        "INSERT INTO anomalies (source_row_id, reason) VALUES (?, ?)",
                        key,
                    )
                    saved.add(key)
                    added += 1

    print(f"Добавлено аномалий: {added}")
    print(f"Уже в базе: {already_saved}")
    print(f"Требуют проверки при импорте: {len(skipped)}")
    for issue in skipped:
        print(issue)


if __name__ == "__main__":
    main()
