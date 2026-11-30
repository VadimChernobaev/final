"""Проверки загрузчика. Запуск: python test_loader.py <папка_с_csv>"""
import sqlite3
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import loader


def test_normalizers():
    assert loader.norm_global_id("GID-8eb51edf") == "GID-8eb51edf"
    assert loader.norm_global_id("gid:8eb51edf") == "GID-8eb51edf"
    assert loader.norm_global_id("8EB51EDF") == "GID-8eb51edf"
    for bad in ("3,69E+08", "3985736"):
        try:
            loader.norm_global_id(bad)
            raise AssertionError(f"{bad} должен считаться битым")
        except ValueError:
            pass
    assert loader.norm_deal_no("D-001090") == "D001090"
    assert loader.norm_deal_no("d001090") == "D001090"
    assert loader.norm_amount("25877391,98") == Decimal("25877391.98")
    assert loader.norm_date("2024-06-30") == "2024-06-30"
    assert loader.norm_fo2_id("f2_5785840a") == "f2_5785840a"
    print("нормализаторы: OK")


def test_control_pair(data_dir):
    """Контрольная пара из спецификации: FO1 f1_6785aabb и FO2 f2_5785840a."""
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "t.db"
        loader.load_all(data_dir, db)
        con = sqlite3.connect(db)
        for local_id in ("f1_6785aabb", "f2_5785840a"):
            gid, fo2, deal = con.execute(
                "SELECT global_id_norm, fo2_id, deal_no_norm FROM records WHERE local_id=?",
                (local_id,)).fetchone()
            assert (gid, fo2, deal) == ("GID-8eb51edf", "f2_5785840a", "D001090"), local_id
        # исходные строки сохранены, битые ID имеют флаг и исходное значение
        n_rows = con.execute("SELECT COUNT(*) FROM source_rows").fetchone()[0]
        n_rec = con.execute("SELECT COUNT(*) FROM records").fetchone()[0]
        assert n_rows == n_rec  # каждой исходной строке - одна запись
        bad = con.execute("SELECT global_id_norm, raw_id_corrupted, original_global_id FROM records "
                          "JOIN source_rows USING(row_id) WHERE raw_id_corrupted=1 LIMIT 1").fetchone()
        assert bad[0] is None and bad[1] == 1 and bad[2]
        con.close()
    print("контрольная пара и source_rows: OK")


if __name__ == "__main__":
    test_normalizers()
    test_control_pair(sys.argv[1] if len(sys.argv) > 1 else "data")
