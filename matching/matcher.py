import hashlib
import re
import time
from collections import defaultdict
import numpy as np
import pandas as pd


def clean_id(val, prefix: str) -> str | None:
    if pd.isna(val) or str(val).strip() == "":
        return None
    s = str(val).strip().lower()
    if s.startswith(prefix) and not s.startswith(f"{prefix}_"):
        return f"{prefix}_{s[len(prefix):]}"
    return s


def extract_f2_from_bo_id(bo_id) -> str | None:
    if pd.isna(bo_id) or str(bo_id).strip() == "":
        return None
    m = re.search(r"(f2_[0-9a-f]{8})", str(bo_id).strip().lower())
    return m.group(1) if m else None


def clean_global_id(val) -> str | None:
    if pd.isna(val) or str(val).strip() == "":
        return None
    s = str(val).strip()
    if "e+" in s.lower() or "," in s:
        return None
    s = re.sub(r"^(gid[-:])", "", s, flags=re.IGNORECASE).lower()
    if len(s) == 7 and re.fullmatch(r"[0-9a-f]{7}", s):
        s = "0" + s
    if re.fullmatch(r"[0-9a-f]{8}", s):
        return f"GID-{s}"
    return None


def make_fallback_gid(seed: str) -> str:
    digest = hashlib.md5(seed.encode("utf-8")).hexdigest()[:8]
    return f"GID-{digest}"


def clean_deal_no(val) -> str | None:
    if pd.isna(val) or str(val).strip() == "":
        return None
    s = str(val).strip().upper()
    if s.startswith("D") and not s.startswith("D-"):
        return f"D-{s[1:]}"
    return s


def parse_amount(val) -> float:
    if pd.isna(val) or str(val).strip() == "":
        return np.nan
    s = str(val).strip().replace('"', "").replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return np.nan


def _norm_currency(val) -> str | None:
    if pd.isna(val) or str(val).strip() == "":
        return None
    return str(val).strip().upper()


def is_raw_id_corrupted(val) -> bool:
    if pd.isna(val) or str(val).strip() == "":
        return False
    return clean_global_id(val) is None


def clean_text(val) -> str | None:
    if pd.isna(val) or str(val).strip() == "":
        return None
    return re.sub(r"\s+", " ", str(val).strip().lower())


def to_iso_date(val) -> str | None:
    if pd.isna(val) or str(val).strip() == "":
        return None
    dt = pd.to_datetime(str(val).strip(), dayfirst=True, errors="coerce")
    return dt.strftime("%Y-%m-%d") if pd.notna(dt) else None
def build_normalized_df(
    fo1: pd.DataFrame,
    fo2: pd.DataFrame,
    bo1: pd.DataFrame,
    bo2: pd.DataFrame,
) -> pd.DataFrame:
    def _build(sys_name: str, df_sys: pd.DataFrame, id_col: str, fo2_col: str | None) -> pd.DataFrame:
        return pd.DataFrame({
            "system": sys_name,
            "local_id": df_sys[id_col],
            "global_id_norm": df_sys["resolved_gid"],
            "fo2_id": df_sys[fo2_col] if fo2_col and fo2_col in df_sys.columns else None,
            "deal_no_norm": df_sys["deal_no_clean"],
            "amount": df_sys["amount_num"],
            "currency": df_sys["curr_clean"] if "curr_clean" in df_sys.columns else None,
            "trade_date": df_sys["trade_date_iso"],
            "maturity_date": df_sys["maturity_date_iso"],
            "leg": df_sys["leg"] if "leg" in df_sys.columns else None,
            "counterparty_inn": df_sys["cp_inn_clean"],
            "raw_id_corrupted": df_sys["raw_id_corrupted"],
        })

    return pd.concat(
        [
            _build("FO1", fo1, "fo1_deal_id", "fo2_ref_clean"),
            _build("FO2", fo2, "fo2_deal_id", "fo2_id_clean"),
            _build("BO1", bo1, "bo1_deal_id", "fo2_id_clean"),
            _build("BO2", bo2, "bo2_deal_id", "fo2_id_clean"),
        ],
        ignore_index=True,
    )


def run_matching(
    fo1_df: pd.DataFrame,
    fo2_df: pd.DataFrame,
    bo1_df: pd.DataFrame,
    bo1_port_df: pd.DataFrame,
    bo2_df: pd.DataFrame,
    bo2_cf_df: pd.DataFrame,
    return_normalized: bool = False,
):
    start_time = time.time()

    fo1, fo2 = fo1_df.copy(), fo2_df.copy()
    bo1, bo1_port = bo1_df.copy(), bo1_port_df.copy()
    bo2, bo2_cf = bo2_df.copy(), bo2_cf_df.copy()

    fo1["fo1_id_clean"] = fo1["fo1_deal_id"].apply(lambda x: clean_id(x, "f1"))
    fo1["fo2_ref_clean"] = fo1["fo2_ref_id"].apply(lambda x: clean_id(x, "f2"))
    fo1["gid_clean"] = fo1["global_id"].apply(clean_global_id)
    fo1["deal_no_clean"] = fo1["deal_no"].apply(clean_deal_no)
    fo1["amount_num"] = fo1["amount"].apply(parse_amount)
    fo1["curr_clean"] = fo1["currency"].apply(_norm_currency) if "currency" in fo1.columns else None

    fo2["fo2_id_clean"] = fo2["fo2_deal_id"].apply(lambda x: clean_id(x, "f2"))
    fo2["fo1_id_clean"] = fo2["fo1_deal_id"].apply(lambda x: clean_id(x, "f1"))
    fo2["gid_clean"] = fo2["global_id"].apply(clean_global_id)
    fo2["deal_no_clean"] = fo2["deal_no"].apply(clean_deal_no)
    fo2["amount_num"] = fo2["amount"].apply(parse_amount)

    for bo_df, id_col, amt_col in [
        (bo1, "bo1_deal_id", "amount"),
        (bo2, "bo2_deal_id", "volume_amount"),
    ]:
        bo_df["fo2_id_clean"] = bo_df["fo2_deal_id"].apply(lambda x: clean_id(x, "f2"))
        bo_df["fo2_id_backup"] = bo_df[id_col].apply(extract_f2_from_bo_id)
        bo_df["gid_clean"] = bo_df["global_id"].apply(clean_global_id)
        bo_df["deal_no_clean"] = bo_df["deal_no"].apply(clean_deal_no)
        bo_df["amount_num"] = bo_df[amt_col].apply(parse_amount)
        bo_df["curr_clean"] = (
            bo_df["currency"].apply(_norm_currency) if "currency" in bo_df.columns else None
        )

    for df_sys in (fo1, fo2, bo1, bo2):
        df_sys["raw_id_corrupted"] = df_sys["global_id"].apply(is_raw_id_corrupted)
        df_sys["trade_date_iso"] = (
            df_sys["trade_date"].apply(to_iso_date) if "trade_date" in df_sys.columns else None
        )
        df_sys["maturity_date_iso"] = (
            df_sys["maturity_date"].apply(to_iso_date) if "maturity_date" in df_sys.columns else None
        )
        df_sys["cp_name_clean"] = (
            df_sys["counterparty_name"].apply(clean_text) if "counterparty_name" in df_sys.columns else None
        )
        df_sys["cp_inn_clean"] = (
            df_sys["counterparty_inn"].apply(
                lambda x: str(x).strip() if pd.notna(x) and str(x).strip() != "" else None
            )
            if "counterparty_inn" in df_sys.columns
            else None
        )

    bo1_port["qty_num"] = bo1_port["quantity"].apply(parse_amount)
    port_agg = bo1_port.groupby("bo1_deal_id", as_index=False).agg(
        portfolios=("portfolio_code", lambda x: ", ".join(sorted(set(x.dropna())))),
        portfolio_rows_count=("portfolio_code", "count"),
        total_qty=("qty_num", "sum"),
    )
    bo1 = bo1.merge(port_agg, on="bo1_deal_id", how="left")

    bo2_cf["cf_amount_num"] = bo2_cf["amount"].apply(parse_amount)
    cf_agg = bo2_cf.groupby("bo2_deal_id", as_index=False).agg(
        cashflow_types=("cashflow_type", lambda x: ", ".join(sorted(set(x.dropna())))),
        cashflow_count=("cashflow_type", "count"),
        total_cashflow=("cf_amount_num", "sum"),
    )
    bo2 = bo2.merge(cf_agg, on="bo2_deal_id", how="left")

    donor_gid_by_f1 = (
        fo2.dropna(subset=["fo1_id_clean", "gid_clean"])
        .drop_duplicates("fo1_id_clean")
        .set_index("fo1_id_clean")["gid_clean"]
        .to_dict()
    )
    donor_gid_by_f2 = {}
    donor_gid_by_dealno = {}
    for df_donor in (fo2, bo1, bo2):
        for _, r in df_donor.dropna(subset=["gid_clean"]).iterrows():
            if pd.notna(r.get("fo2_id_clean")) and r["fo2_id_clean"] not in donor_gid_by_f2:
                donor_gid_by_f2[r["fo2_id_clean"]] = r["gid_clean"]
            if pd.notna(r.get("fo2_id_backup")) and r["fo2_id_backup"] not in donor_gid_by_f2:
                donor_gid_by_f2[r["fo2_id_backup"]] = r["gid_clean"]
            if pd.notna(r.get("deal_no_clean")) and r["deal_no_clean"] not in donor_gid_by_dealno:
                donor_gid_by_dealno[r["deal_no_clean"]] = r["gid_clean"]

    def resolve_fo1_gid(row):
        if pd.notna(row["gid_clean"]):
            return row["gid_clean"], "native_gid"
        if pd.notna(row["fo1_id_clean"]) and row["fo1_id_clean"] in donor_gid_by_f1:
            return donor_gid_by_f1[row["fo1_id_clean"]], "donor_gid_by_f1_id"
        if pd.notna(row["fo2_ref_clean"]) and row["fo2_ref_clean"] in donor_gid_by_f2:
            return donor_gid_by_f2[row["fo2_ref_clean"]], "donor_gid_by_f2_ref"
        if pd.notna(row["deal_no_clean"]) and row["deal_no_clean"] in donor_gid_by_dealno:
            return donor_gid_by_dealno[row["deal_no_clean"]], "donor_gid_by_deal_no"
        seed = str(row["fo1_id_clean"] or row["deal_no_clean"] or row.name)
        return make_fallback_gid(seed), "generated_gid"

    fo1["resolved_gid"], fo1["link_method"] = zip(*fo1.apply(resolve_fo1_gid, axis=1))

    f1_by_id = dict(zip(fo1["fo1_id_clean"].dropna(), fo1["resolved_gid"]))
    f1_by_f2ref = dict(zip(fo1["fo2_ref_clean"].dropna(), fo1["resolved_gid"]))
    f1_by_dealno = dict(zip(fo1["deal_no_clean"].dropna(), fo1["resolved_gid"]))
    valid_gids = set(fo1["resolved_gid"].dropna())

    # Запасной ключ (ИНН, дата, сумма): храним множество всех уникальных GID
    f1_gids_by_business_key: dict[tuple, set[str]] = defaultdict(set)
    for _, r in fo1.iterrows():
        if pd.notna(r["cp_inn_clean"]) and pd.notna(r["trade_date_iso"]) and pd.notna(r["amount_num"]):
            key = (r["cp_inn_clean"], r["trade_date_iso"], round(float(r["amount_num"]), 2))
            f1_gids_by_business_key[key].add(r["resolved_gid"])

    def _lookup_business_key(row) -> tuple[str | None, bool]:
        """Возвращает (gid, is_ambiguous). Если найдено >= 2 GID, связь не ставится."""
        if pd.notna(row.get("cp_inn_clean")) and pd.notna(row.get("trade_date_iso")) and pd.notna(row.get("amount_num")):
            key = (row["cp_inn_clean"], row["trade_date_iso"], round(float(row["amount_num"]), 2))
            matched_gids = f1_gids_by_business_key.get(key, set())
            if len(matched_gids) == 1:
                return next(iter(matched_gids)), False
            if len(matched_gids) >= 2:
                return None, True
        return None, False

    def resolve_fo2_gid(row):
        if pd.notna(row["fo1_id_clean"]) and row["fo1_id_clean"] in f1_by_id:
            return f1_by_id[row["fo1_id_clean"]], "fo1_deal_id", False
        if pd.notna(row["gid_clean"]) and row["gid_clean"] in valid_gids:
            return row["gid_clean"], "global_id", False
        if pd.notna(row["fo2_id_clean"]) and row["fo2_id_clean"] in f1_by_f2ref:
            return f1_by_f2ref[row["fo2_id_clean"]], "fo2_ref_id", False
        if pd.notna(row["deal_no_clean"]) and row["deal_no_clean"] in f1_by_dealno:
            return f1_by_dealno[row["deal_no_clean"]], "deal_no", False
        biz_gid, is_ambiguous = _lookup_business_key(row)
        if biz_gid:
            return biz_gid, "inn_date_amount", False
        return None, None, is_ambiguous

    fo2["resolved_gid"], fo2["link_method"], fo2["biz_key_ambiguous"] = zip(
        *fo2.apply(resolve_fo2_gid, axis=1)
    )

    f2_to_gid = (
        fo2.dropna(subset=["fo2_id_clean", "resolved_gid"])
        .drop_duplicates("fo2_id_clean")
        .set_index("fo2_id_clean")["resolved_gid"]
        .to_dict()
    )

    def resolve_bo_gid(row):
        if pd.notna(row["fo2_id_clean"]) and row["fo2_id_clean"] in f2_to_gid:
            return f2_to_gid[row["fo2_id_clean"]], "fo2_deal_id", False
        if pd.notna(row["fo2_id_backup"]) and row["fo2_id_backup"] in f2_to_gid:
            return f2_to_gid[row["fo2_id_backup"]], "extracted_f2_from_bo_id", False
        if pd.notna(row["gid_clean"]) and row["gid_clean"] in valid_gids:
            return row["gid_clean"], "global_id", False
        if pd.notna(row["fo2_id_clean"]) and row["fo2_id_clean"] in f1_by_f2ref:
            return f1_by_f2ref[row["fo2_id_clean"]], "fo2_ref_id", False
        if pd.notna(row["fo2_id_backup"]) and row["fo2_id_backup"] in f1_by_f2ref:
            return f1_by_f2ref[row["fo2_id_backup"]], "extracted_f2_ref_id", False
        if pd.notna(row["deal_no_clean"]) and row["deal_no_clean"] in f1_by_dealno:
            return f1_by_dealno[row["deal_no_clean"]], "deal_no", False
        biz_gid, is_ambiguous = _lookup_business_key(row)
        if biz_gid:
            return biz_gid, "inn_date_amount", False
        return None, None, is_ambiguous

    for bo_df in (bo1, bo2):
        bo_df["resolved_gid"], bo_df["link_method"], bo_df["biz_key_ambiguous"] = zip(
            *bo_df.apply(resolve_bo_gid, axis=1)
        )
    fo2_agg = fo2.dropna(subset=["resolved_gid"]).groupby("resolved_gid", as_index=False).agg(
        fo2_deal_ids=("fo2_deal_id", lambda x: ", ".join(sorted(set(x.dropna())))),
        fo2_legs_count=("fo2_deal_id", "count"),
        fo2_legs=("leg", lambda x: "/".join(sorted(set(x.dropna())))),
        fo2_total_amount=("amount_num", "sum"),
    )

    bo1_agg = bo1.dropna(subset=["resolved_gid"]).groupby("resolved_gid", as_index=False).agg(
        bo1_deal_ids=("bo1_deal_id", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo1_records_count=("bo1_deal_id", "count"),
        bo1_total_amount=("amount_num", "sum"),
        bo1_currencies=("curr_clean", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo1_portfolios=("portfolios", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo1_isin=("isin", lambda x: ", ".join(sorted(set(x.dropna())))),
    )

    bo2_agg = bo2.dropna(subset=["resolved_gid"]).groupby("resolved_gid", as_index=False).agg(
        bo2_deal_ids=("bo2_deal_id", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo2_records_count=("bo2_deal_id", "count"),
        bo2_total_amount=("amount_num", "sum"),
        bo2_currencies=("curr_clean", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo2_cashflows=("cashflow_types", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo2_isin=("isin", lambda x: ", ".join(sorted(set(x.dropna())))),
    )

    master_cols = [
        "resolved_gid", "fo1_deal_id", "deal_no_clean", "deal_type",
        "amount_num", "currency", "trade_date_iso", "maturity_date_iso",
        "cp_name_clean", "cp_inn_clean",
    ]
    master = fo1[master_cols].rename(
        columns={
            "resolved_gid": "global_id",
            "deal_no_clean": "deal_no",
            "amount_num": "fo1_amount",
            "trade_date_iso": "trade_date",
            "maturity_date_iso": "maturity_date",
            "cp_name_clean": "counterparty_name",
            "cp_inn_clean": "counterparty_inn",
        }
    )

    master = master.merge(fo2_agg, left_on="global_id", right_on="resolved_gid", how="left").drop(columns=["resolved_gid"])
    master = master.merge(bo1_agg, left_on="global_id", right_on="resolved_gid", how="left").drop(columns=["resolved_gid"])
    master = master.merge(bo2_agg, left_on="global_id", right_on="resolved_gid", how="left").drop(columns=["resolved_gid"])
    def evaluate_row(row):
        reasons = []
        has_fo2 = pd.notna(row["fo2_deal_ids"])
        has_bo1 = pd.notna(row["bo1_deal_ids"])
        has_bo2 = pd.notna(row["bo2_deal_ids"])

        if not has_fo2:
            reasons.append("Отсутствует запись в FO2")
        if not has_bo1 and not has_bo2:
            reasons.append("Не найдена в бэк-офисе (BO1/BO2)")
        elif has_bo1 and has_bo2:
            reasons.append("Конфликт: сделка есть и в BO1, и в BO2")

        if pd.isna(row["fo1_amount"]) or row["fo1_amount"] == 0:
            reasons.append("Не заполнена сумма в FO1")
        if pd.isna(row["currency"]) or str(row["currency"]).strip() == "":
            reasons.append("Не указана валюта в FO1")
        if pd.isna(row["trade_date"]) or str(row["trade_date"]).strip() == "":
            reasons.append("Нет даты сделки в FO1")

        if has_fo2 and (has_bo1 ^ has_bo2):
            fo2_legs = int(row["fo2_legs_count"])
            bo_recs = int(row["bo1_records_count"] if has_bo1 else row["bo2_records_count"])
            bo_name = "BO1" if has_bo1 else "BO2"
            if fo2_legs != bo_recs:
                reasons.append(f"Несовпадение числа ног: FO2={fo2_legs}, {bo_name}={bo_recs}")

        fo1_curr = _norm_currency(row["currency"])
        if fo1_curr and (has_bo1 ^ has_bo2):
            bo_curr_str = row["bo1_currencies"] if has_bo1 else row["bo2_currencies"]
            bo_name = "BO1" if has_bo1 else "BO2"
            if pd.notna(bo_curr_str) and str(bo_curr_str).strip() != "":
                bo_currs = {c.strip() for c in str(bo_curr_str).split(",") if c.strip()}
                if bo_currs and bo_currs != {fo1_curr}:
                    reasons.append(f"Расхождение валюты: FO1={fo1_curr}, {bo_name}={bo_curr_str}")

        bo_sum = row["bo1_total_amount"] if has_bo1 else (row["bo2_total_amount"] if has_bo2 else np.nan)
        if pd.notna(row["fo1_amount"]) and pd.notna(bo_sum) and abs(row["fo1_amount"] - bo_sum) > 1.0:
            reasons.append(f"Расхождение суммы: FO1={row['fo1_amount']:.2f}, BO={bo_sum:.2f}")

        return ("ANOMALY", "; ".join(reasons)) if reasons else ("MATCHED_1_TO_1", "ОК")

    master["match_status"], master["anomaly_reason"] = zip(*master.apply(evaluate_row, axis=1))

    def _missing_fields_note(row, fields: list[str]) -> str:
        missing = [f for f in fields if f in row.index and (pd.isna(row[f]) or str(row[f]).strip() == "")]
        return f" | Отсутствуют поля: {', '.join(missing)}" if missing else ""

    anomalies_list = []
    for _, r in master[master["match_status"] == "ANOMALY"].iterrows():
        anomalies_list.append({
            "global_id": r["global_id"],
            "source_system": "FO1 / Cross-System",
            "local_deal_id": r["fo1_deal_id"],
            "deal_no": r["deal_no"],
            "deal_type": r["deal_type"],
            "amount": r["fo1_amount"],
            "reason": r["anomaly_reason"],
        })

    check_cols = ["global_id", "deal_no", "currency", "trade_date", "counterparty_inn"]
    for sys_name, df_sys, id_col, base_reason in [
        ("FO2", fo2, "fo2_deal_id", "Запись FO2 без пары в FO1"),
        ("BO1", bo1, "bo1_deal_id", "Запись BO1 без пары в FO"),
        ("BO2", bo2, "bo2_deal_id", "Запись BO2 без пары в FO"),
    ]:
        for _, r in df_sys[df_sys["resolved_gid"].isna()].iterrows():
            if r.get("biz_key_ambiguous"):
                reason_text = "Найдено несколько сделок с одинаковыми ИНН, датой и суммой"
            else:
                note = _missing_fields_note(r, check_cols)
                reason_text = f"{base_reason}{note}"
            anomalies_list.append({
                "global_id": r["gid_clean"],
                "source_system": sys_name,
                "local_deal_id": r[id_col],
                "deal_no": r["deal_no_clean"],
                "deal_type": r.get("deal_type"),
                "amount": r["amount_num"],
                "reason": reason_text,
            })

    anomalies_df = pd.DataFrame(anomalies_list)

    links_records = []
    for sys_name, df_sys, id_col in [
        ("FO1", fo1, "fo1_deal_id"),
        ("FO2", fo2, "fo2_deal_id"),
        ("BO1", bo1, "bo1_deal_id"),
        ("BO2", bo2, "bo2_deal_id"),
    ]:
        for _, r in df_sys.iterrows():
            links_records.append({
                "global_id": r["resolved_gid"],
                "source_system": sys_name,
                "local_deal_id": r[id_col],
                "link_method": r["link_method"] if pd.notna(r["resolved_gid"]) else "unmatched",
                "is_manual": False,
            })

    links_df = pd.DataFrame(
        links_records,
        columns=["global_id", "source_system", "local_deal_id", "link_method", "is_manual"],
    )

    total_deals = len(master)
    matched_count = int((master["match_status"] == "MATCHED_1_TO_1").sum())

    metrics = {
        "total_fo1_deals": total_deals,
        "matched_1_to_1_count": matched_count,
        "match_rate_percent": round((matched_count / total_deals) * 100, 2) if total_deals > 0 else 0.0,
        "anomalies_total_count": len(anomalies_df),
        "links_total_count": len(links_df),
        "processing_time_sec": round(time.time() - start_time, 3),
    }

    if return_normalized:
        normalized_df = build_normalized_df(fo1, fo2, bo1, bo2)
        return master, anomalies_df, links_df, normalized_df, metrics

    return master, anomalies_df, links_df, metrics


if __name__ == "__main__":
    m_df, a_df, l_df, norm_df, stats = run_matching(
        pd.read_csv("FO1.csv"),
        pd.read_csv("FO2.csv"),
        pd.read_csv("BO1.csv"),
        pd.read_csv("BO1_portfolio.csv"),
        pd.read_csv("BO2.csv"),
        pd.read_csv("BO2_cashflows.csv"),
        return_normalized=True,
    )
    print(stats)
    m_df.to_csv("result_master_1to1.csv", index=False)
    a_df.to_csv("result_anomalies.csv", index=False)
    l_df.to_csv("result_links.csv", index=False)
    norm_df.to_csv("result_normalized.csv", index=False)
