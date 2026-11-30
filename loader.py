"""
loader.py - задача 1 (подготовка данных).
Читает 6 CSV-выгрузок, приводит записи к общему формату и кладёт в SQLite.

Запуск:   python loader.py <папка_с_csv> [файл_базы.db]
Результат: таблицы source_rows (исходные строки), records (общий формат),
           load_issues (значения, которые не удалось привести к формату).
"""
import io
import json
import re
import sqlite3
import sys
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# 1. Соответствие полей: общее поле -> колонка в выгрузке.
#    Для каждой выгрузки загружается из field_mapping.xlsx.
# ---------------------------------------------------------------------------
COMMON_FIELDS = [
    "global_id_norm", "fo2_id", "deal_no_norm", "amount", "currency",
    "trade_date", "maturity_date", "report_date", "review_date",
    "valuation_date", "cashflow_date", "leg", "counterparty_inn",
]

def read_field_mapping():
    mapping_path = Path(__file__).with_name("field_mapping.xlsx")
    try:
        table = pd.read_excel(
            mapping_path, sheet_name="Соответствие полей",
            engine="openpyxl", dtype=str, keep_default_na=False,
        )
    except ImportError as error:
        raise RuntimeError(
            "Для чтения field_mapping.xlsx установи openpyxl: python -m pip install openpyxl"
        ) from error

    fields = table.set_index("Общее поле", verify_integrity=True)
    required = {"system", "local_id", *COMMON_FIELDS}
    missing = required.difference(fields.index)
    if missing:
        raise ValueError(f"В field_mapping.xlsx отсутствуют поля: {', '.join(sorted(missing))}")

    sources = {}
    for header in fields.columns:
        if header in {"Тип", "Правило нормализации"}:
            continue
        match = re.fullmatch(r"([A-Za-z0-9_]+) \(([A-D])\)", header)
        if not match:
            raise ValueError(f"Неизвестный заголовок выгрузки: {header!r}")
        name, system = match.groups()
        column = fields[header].str.strip()
        local_id = column["local_id"]
        if name in sources or column["system"] != system or not local_id or local_id.startswith("-"):
            raise ValueError(f"Проверь код системы и local_id для {header} в field_mapping.xlsx.")

        sources[name] = {
            "system": system,
            "local_id": local_id,
            "fields": {
                field: column[field] for field in COMMON_FIELDS
                if column[field] and not column[field].startswith("-")
            },
        }

    if len(sources) != 6:
        raise ValueError("В field_mapping.xlsx должны быть описаны шесть выгрузок.")
    return sources


# ---------------------------------------------------------------------------
# 2. Нормализаторы. Правило: пустое значение -> None (это не ошибка),
#    непустое, но не распознанное -> ValueError (попадёт в load_issues).
# ---------------------------------------------------------------------------
def clean(value):
    """Убирает \\r и пробелы по краям; пустая строка -> None."""
    value = str(value).replace("\r", "").strip()
    return value or None


def norm_global_id(raw):
    # GID-8eb51edf, gid:8eb51edf, 8EB51EDF -> GID-8eb51edf
    m = re.fullmatch(r"(?:gid[-:])?([0-9a-f]{8})", raw, re.IGNORECASE)
    if not m:  # например "3,69E+08" - Excel испортил ID
        raise ValueError(raw)
    return "GID-" + m.group(1).lower()


def norm_fo2_id(raw):
    raw = raw.lower()
    if not re.fullmatch(r"f2_[0-9a-f]{8}", raw):  # f2_missing_..., f25454edea6
        raise ValueError(raw)
    return raw


def norm_deal_no(raw):
    # D-001090, d001090 -> D001090 (ведущие нули сохраняем)
    value = re.sub(r"[-\s]", "", raw).upper()
    if not re.fullmatch(r"D\d+", value):
        raise ValueError(raw)
    return value


def norm_amount(raw):
    # "25877391,98" -> Decimal("25877391.98")
    try:
        return Decimal(raw.replace(" ", "").replace(",", ".")).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(raw)


def norm_date(raw):
    return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()  # ValueError, если дата битая


def norm_currency(raw):
    if not re.fullmatch(r"[A-Za-z]{3}", raw):
        raise ValueError(raw)
    return raw.upper()


def norm_leg(raw):
    if raw.upper() not in ("BUY", "SELL"):
        raise ValueError(raw)
    return raw.upper()


def norm_inn(raw):
    if not re.fullmatch(r"\d{10,12}", raw):
        raise ValueError(raw)
    return raw  # текстом, чтобы не потерять ведущие нули


NORMALIZERS = {
    "global_id_norm": norm_global_id, "fo2_id": norm_fo2_id,
    "deal_no_norm": norm_deal_no, "amount": norm_amount,
    "currency": norm_currency, "leg": norm_leg, "counterparty_inn": norm_inn,
    "trade_date": norm_date, "maturity_date": norm_date, "report_date": norm_date,
    "review_date": norm_date, "valuation_date": norm_date, "cashflow_date": norm_date,
}


# ---------------------------------------------------------------------------
# 3. Чтение и преобразование
# ---------------------------------------------------------------------------
def read_csv(path):
    """В выгрузках строки заканчиваются на \\r\\r\\n, поэтому \\r выбрасываем заранее.
    Всё читаем как текст: pandas не должен сам решать, что такое число."""
    text = Path(path).read_text(encoding="utf-8-sig").replace("\r", "")
    df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    return df


def convert_row(cfg, row):
    """Одна строка выгрузки -> (запись в общем формате, список проблем)."""
    fields, issues = cfg["fields"], []
    rec = {name: None for name in COMMON_FIELDS}
    for name, column in fields.items():
        raw = clean(row.get(column, ""))
        if raw is None:
            continue
        try:
            rec[name] = NORMALIZERS[name](raw)
        except ValueError:
            issues.append((name, raw))
    # global_id заполнен, но не распознан -> raw_id_corrupted
    rec["raw_id_corrupted"] = any(field == "global_id_norm" for field, _ in issues)
    return rec, issues


SCHEMA = """
DROP TABLE IF EXISTS load_issues; DROP TABLE IF EXISTS records; DROP TABLE IF EXISTS source_rows;
CREATE TABLE source_rows (
    row_id INTEGER PRIMARY KEY, system TEXT, source_file TEXT, row_number INTEGER,
    local_id TEXT, original_global_id TEXT, raw_json TEXT);
CREATE TABLE records (
    row_id INTEGER PRIMARY KEY REFERENCES source_rows(row_id),
    system TEXT, local_id TEXT, global_id_norm TEXT, fo2_id TEXT, deal_no_norm TEXT,
    amount TEXT, currency TEXT, trade_date TEXT, maturity_date TEXT, report_date TEXT,
    review_date TEXT, valuation_date TEXT, cashflow_date TEXT, leg TEXT,
    counterparty_inn TEXT, raw_id_corrupted INTEGER);
CREATE TABLE load_issues (
    row_id INTEGER REFERENCES source_rows(row_id), source_file TEXT, field TEXT, raw_value TEXT);
CREATE INDEX idx_rec_gid ON records(global_id_norm);
CREATE INDEX idx_rec_fo2 ON records(fo2_id);
"""


def load_all(data_dir, db_path):
    """Загружает все выгрузки в SQLite. Возвращает статистику."""
    sources = read_field_mapping()
    frames = {}
    for name, cfg in sources.items():
        path = Path(data_dir) / f"{name}.csv"
        df = read_csv(path)
        required = {cfg["local_id"], *cfg["fields"].values()}
        missing = required.difference(df.columns)
        if missing:
            raise ValueError(f"В {path.name} отсутствуют столбцы: {', '.join(sorted(missing))}")
        frames[name] = df

    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    row_id, stats = 0, {}
    for name, cfg in sources.items():
        df = frames[name]
        n_issues = 0
        for i, row in enumerate(df.to_dict("records"), start=2):  # строка 1 - заголовок
            row_id += 1
            rec, issues = convert_row(cfg, row)
            raw_gid = clean(row.get(cfg["fields"].get("global_id_norm"), ""))
            con.execute("INSERT INTO source_rows VALUES (?,?,?,?,?,?,?)",
                        (row_id, cfg["system"], name, i, clean(row[cfg["local_id"]]),
                         raw_gid, json.dumps(row, ensure_ascii=False)))
            con.execute(
                "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (row_id, cfg["system"], clean(row[cfg["local_id"]]), rec["global_id_norm"],
                 rec["fo2_id"], rec["deal_no_norm"],
                 None if rec["amount"] is None else str(rec["amount"]),  # Decimal хранится текстом
                 rec["currency"], rec["trade_date"], rec["maturity_date"],
                 rec["report_date"], rec["review_date"], rec["valuation_date"],
                 rec["cashflow_date"], rec["leg"], rec["counterparty_inn"],
                 int(rec["raw_id_corrupted"])))
            for field, raw in issues:
                con.execute("INSERT INTO load_issues VALUES (?,?,?,?)", (row_id, name, field, raw))
            n_issues += len(issues)
        stats[name] = {"rows": len(df), "issues": n_issues}
    con.commit()
    con.close()
    return stats


if __name__ == "__main__":
    data_dir = sys.argv[1] if len(sys.argv) > 1 else "data"
    db_path = sys.argv[2] if len(sys.argv) > 2 else "global_id.db"
    t0 = time.time()
    stats = load_all(data_dir, db_path)
    for name, s in stats.items():
        print(f"{name:15} строк: {s['rows']:5}  проблем нормализации: {s['issues']}")
    print(f"Готово за {time.time() - t0:.1f} с -> {db_path}")
