-- SQLite. Включайте проверку внешних ключей при каждом подключении.
PRAGMA foreign_keys = ON;

BEGIN;

CREATE TABLE IF NOT EXISTS deals (
    global_id TEXT PRIMARY KEY NOT NULL CHECK (length(trim(global_id)) > 0)
);

-- Координаты строки в исходной выгрузке позволяют проверить результат вручную.
CREATE TABLE IF NOT EXISTS source_rows (
    id INTEGER PRIMARY KEY,
    source_system TEXT NOT NULL CHECK (source_system IN ('A', 'B', 'C', 'D')),
    file_name TEXT NOT NULL,
    sheet_name TEXT NOT NULL DEFAULT '',
    row_number INTEGER NOT NULL CHECK (row_number > 0),
    local_id TEXT,
    original_global_id TEXT,
    raw_data TEXT NOT NULL, -- исходные значения полей в формате JSON
    UNIQUE (source_system, file_name, sheet_name, row_number)
);

-- Одна подтверждённая привязка на строку. У сделки может быть несколько строк.
CREATE TABLE IF NOT EXISTS matches (
    source_row_id INTEGER PRIMARY KEY REFERENCES source_rows(id),
    global_id TEXT NOT NULL REFERENCES deals(global_id),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0)
);

CREATE INDEX IF NOT EXISTS matches_by_deal ON matches(global_id);

CREATE TABLE IF NOT EXISTS anomalies (
    id INTEGER PRIMARY KEY,
    source_row_id INTEGER NOT NULL REFERENCES source_rows(id),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved'))
);

COMMIT;
