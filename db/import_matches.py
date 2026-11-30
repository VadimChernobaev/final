import csv
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path


SOURCES = {
    "FO1": ("A", "FO1.csv"),
    "FO2": ("C", "FO2.csv"),
    "BO1": ("B", "BO1.csv"),
    "BO2": ("D", "BO2.csv"),
}
REQUIRED_COLUMNS = {"source_system", "local_deal_id", "global_id", "link_method"}


def main():
    db_folder = Path(__file__).resolve().parent
    database = db_folder / "deals.db"
    report = db_folder.parent / "data" / "raw" / "result_links.csv"
    if not database.is_file():
        raise SystemExit("Сначала запусти db/import_fo1.py.")
    if not report.is_file():
        raise SystemExit("Сначала запусти matcher.py из папки data/raw.")

    candidates = defaultdict(dict)
    review = []
    unresolved = 0
    with report.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        missing_columns = REQUIRED_COLUMNS.difference(reader.fieldnames or [])
        if missing_columns:
            raise SystemExit(f"В {report.name} отсутствуют столбцы: {', '.join(sorted(missing_columns))}")
        for row in reader:
            if None in row or None in row.values():
                raise SystemExit(f"{report.name}, строка {reader.line_num}: неверное число полей.")
            global_id = row["global_id"].strip()
            if not global_id:
                unresolved += 1
                continue
            system = row["source_system"].strip()
            local_id = row["local_deal_id"]
            reason = row["link_method"].strip()
            if system not in SOURCES or not local_id.strip() or not reason:
                review.append(f"Строка отчёта {reader.line_num}: неизвестная система или пустой ID/метод.")
                continue
            candidates[system, local_id].setdefault(global_id, reason)

    added = 0
    already_saved = 0
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=rw", uri=True)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            source_index = defaultdict(list)
            for row_id, system, file_name, local_id in connection.execute(
                "SELECT id, source_system, file_name, local_id FROM source_rows WHERE sheet_name = ''"
            ):
                source_index[system, file_name, local_id].append(row_id)
            for (system, local_id), deals in candidates.items():
                label = f"{system} / {local_id}"
                if len(deals) != 1:
                    review.append(f"{label}: несколько Global ID в отчёте — {', '.join(sorted(deals))}.")
                    continue
                source_system, file_name = SOURCES[system]
                row_ids = source_index[source_system, file_name, local_id]
                if len(row_ids) != 1:
                    review.append(f"{label}: найдено исходных строк — {len(row_ids)}.")
                    continue

                (row_id,) = row_ids
                ((global_id, reason),) = deals.items()
                saved = connection.execute(
                    "SELECT global_id FROM matches WHERE source_row_id = ?", (row_id,)
                ).fetchone()
                if saved is not None:
                    if saved[0] == global_id:
                        already_saved += 1
                    else:
                        review.append(f"{label}: в базе {saved[0]}, в отчёте {global_id}.")
                    continue

                connection.execute(
                    "INSERT INTO deals (global_id) VALUES (?) ON CONFLICT (global_id) DO NOTHING",
                    (global_id,),
                )
                connection.execute(
                    "INSERT INTO matches (source_row_id, global_id, reason) VALUES (?, ?, ?)",
                    (row_id, global_id, reason),
                )
                added += 1

    print(f"Добавлено привязок: {added}")
    print(f"Уже в базе: {already_saved}")
    print(f"Строк отчёта без Global ID: {unresolved}")
    print(f"Требуют проверки при импорте: {len(review)}")
    for issue in review:
        print(issue)


if __name__ == "__main__":
    main()
