import re
import time
import pandas as pd
import numpy as np


def clean_id(val, prefix: str) -> str | None:
    if pd.isna(val) or str(val).strip() == "":
        return None
    s = str(val).strip().lower()
    if s.startswith(prefix) and not s.startswith(f"{prefix}_"):
        return f"{prefix}_{s[len(prefix):]}"
    return s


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


def run_matching(
    fo1_df: pd.DataFrame,
    fo2_df: pd.DataFrame,
    bo1_df: pd.DataFrame,
    bo1_port_df: pd.DataFrame,
    bo2_df: pd.DataFrame,
    bo2_cf_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    start_time = time.time()

    fo1, fo2 = fo1_df.copy(), fo2_df.copy()
    bo1, bo1_port = bo1_df.copy(), bo1_port_df.copy()
    bo2, bo2_cf = bo2_df.copy(), bo2_cf_df.copy()

    fo1["fo1_id_clean"] = fo1["fo1_deal_id"].apply(lambda x: clean_id(x, "f1"))
    fo1["fo2_ref_clean"] = fo1["fo2_ref_id"].apply(lambda x: clean_id(x, "f2"))
    fo1["gid_clean"] = fo1["global_id"].apply(clean_global_id)
    fo1["deal_no_clean"] = fo1["deal_no"].apply(clean_deal_no)
    fo1["amount_num"] = fo1["amount"].apply(parse_amount)

    fo2["fo2_id_clean"] = fo2["fo2_deal_id"].apply(lambda x: clean_id(x, "f2"))
    fo2["fo1_id_clean"] = fo2["fo1_deal_id"].apply(lambda x: clean_id(x, "f1"))
    fo2["gid_clean"] = fo2["global_id"].apply(clean_global_id)
    fo2["deal_no_clean"] = fo2["deal_no"].apply(clean_deal_no)
    fo2["amount_num"] = fo2["amount"].apply(parse_amount)

    bo1["fo2_id_clean"] = bo1["fo2_deal_id"].apply(lambda x: clean_id(x, "f2"))
    bo1["gid_clean"] = bo1["global_id"].apply(clean_global_id)
    bo1["deal_no_clean"] = bo1["deal_no"].apply(clean_deal_no)
    bo1["amount_num"] = bo1["amount"].apply(parse_amount)

    bo2["fo2_id_clean"] = bo2["fo2_deal_id"].apply(lambda x: clean_id(x, "f2"))
    bo2["gid_clean"] = bo2["global_id"].apply(clean_global_id)
    bo2["deal_no_clean"] = bo2["deal_no"].apply(clean_deal_no)
    bo2["amount_num"] = bo2["volume_amount"].apply(parse_amount)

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
        f1_by_id = dict(zip(fo1["fo1_id_clean"].dropna(), fo1["gid_clean"]))
    f1_by_f2ref = dict(zip(fo1["fo2_ref_clean"].dropna(), fo1["gid_clean"]))
    f1_by_dealno = dict(zip(fo1["deal_no_clean"].dropna(), fo1["gid_clean"]))
    valid_gids = set(fo1["gid_clean"].dropna())

    def resolve_fo2_gid(row):
        if row["fo1_id_clean"] in f1_by_id:
            return f1_by_id[row["fo1_id_clean"]]
        if pd.notna(row["gid_clean"]) and row["gid_clean"] in valid_gids:
            return row["gid_clean"]
        if row["fo2_id_clean"] in f1_by_f2ref:
            return f1_by_f2ref[row["fo2_id_clean"]]
        if row["deal_no_clean"] in f1_by_dealno:
            return f1_by_dealno[row["deal_no_clean"]]
        return None

    fo2["resolved_gid"] = fo2.apply(resolve_fo2_gid, axis=1)
    f2_to_gid = dict(zip(fo2["fo2_id_clean"].dropna(), fo2["resolved_gid"]))

    def resolve_bo_gid(row):
        if row["fo2_id_clean"] in f2_to_gid and pd.notna(f2_to_gid[row["fo2_id_clean"]]):
            return f2_to_gid[row["fo2_id_clean"]]
        if pd.notna(row["gid_clean"]) and row["gid_clean"] in valid_gids:
            return row["gid_clean"]
        if row["deal_no_clean"] in f1_by_dealno:
            return f1_by_dealno[row["deal_no_clean"]]
        return None

    bo1["resolved_gid"] = bo1.apply(resolve_bo_gid, axis=1)
    bo2["resolved_gid"] = bo2.apply(resolve_bo_gid, axis=1)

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
        bo1_portfolios=("portfolios", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo1_isin=("isin", lambda x: ", ".join(sorted(set(x.dropna())))),
    )

    bo2_agg = bo2.dropna(subset=["resolved_gid"]).groupby("resolved_gid", as_index=False).agg(
        bo2_deal_ids=("bo2_deal_id", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo2_records_count=("bo2_deal_id", "count"),
        bo2_total_amount=("amount_num", "sum"),
        bo2_cashflows=("cashflow_types", lambda x: ", ".join(sorted(set(x.dropna())))),
        bo2_isin=("isin", lambda x: ", ".join(sorted(set(x.dropna())))),
    )

    master = fo1[
        [
            "gid_clean", "fo1_deal_id", "deal_no_clean", "deal_type",
            "amount_num", "currency", "trade_date", "maturity_date",
            "counterparty_name", "counterparty_inn",
        ]
    ].rename(columns={"gid_clean": "global_id", "deal_no_clean": "deal_no", "amount_num": "fo1_amount"})

    master = master.merge(fo2_agg, left_on="global_id", right_on="resolved_gid", how="left").drop(columns=["resolved_gid"])
    master = master.merge(bo1_agg, left_on="global_id", right_on="resolved_gid", how="left").drop(columns=["resolved_gid"])
    master = master.merge(bo2_agg, left_on="global_id", right_on="resolved_gid", how="left").drop(columns=["resolved_gid"])

    def evaluate_row(row):
        reasons = []
        if pd.isna(row["fo2_deal_ids"]):
            reasons.append("Отсутствует запись в FO2")
        has_bo1, has_bo2 = pd.notna(row["bo1_deal_ids"]), pd.notna(row["bo2_deal_ids"])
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

        bo_sum = row["bo1_total_amount"] if has_bo1 else (row["bo2_total_amount"] if has_bo2 else np.nan)
        if pd.notna(row["fo1_amount"]) and pd.notna(bo_sum) and abs(row["fo1_amount"] - bo_sum) > 1.0:
            reasons.append(f"Расхождение суммы: FO1={row['fo1_amount']:.2f}, BO={bo_sum:.2f}")

        return ("ANOMALY", "; ".join(reasons)) if reasons else ("MATCHED_1_TO_1", "ОК")

    status_res = master.apply(evaluate_row, axis=1)
    master["match_status"] = [r[0] for r in status_res]
    master["anomaly_reason"] = [r[1] for r in status_res]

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

    for _, r in bo1[bo1["resolved_gid"].isna()].iterrows():
        anomalies_list.append({
            "global_id": None,
            "source_system": "BO1",
            "local_deal_id": r["bo1_deal_id"],
            "deal_no": r["deal_no_clean"],
            "deal_type": r["deal_type"],
            "amount": r["amount_num"],
            "reason": f"Запись BO1 без пары в FO (fo2_id={r['fo2_deal_id']})",
        })

    for _, r in bo2[bo2["resolved_gid"].isna()].iterrows():
        anomalies_list.append({
            "global_id": None,
            "source_system": "BO2",
            "local_deal_id": r["bo2_deal_id"],
            "deal_no": r["deal_no_clean"],
            "deal_type": r["deal_type"],
            "amount": r["amount_num"],
            "reason": f"Запись BO2 без пары в FO (fo2_id={r['fo2_deal_id']})",
        })

    anomalies_df = pd.DataFrame(anomalies_list)
    total_deals = len(master)
    matched_count = int((master["match_status"] == "MATCHED_1_TO_1").sum())

    metrics = {
        "total_fo1_deals": total_deals,
        "matched_1_to_1_count": matched_count,
        "match_rate_percent": round((matched_count / total_deals) * 100, 2) if total_deals > 0 else 0.0,
        "anomalies_total_count": len(anomalies_df),
        "processing_time_sec": round(time.time() - start_time, 3),
    }

    return master, anomalies_df, metrics


if __name__ == "__main__":
    m_df, a_df, stats = run_matching(
        pd.read_csv("FO1.csv"),
        pd.read_csv("FO2.csv"),
        pd.read_csv("BO1.csv"),
        pd.read_csv("BO1_portfolio.csv"),
        pd.read_csv("BO2.csv"),
        pd.read_csv("BO2_cashflows.csv"),
    )
    print(stats)
    m_df.to_csv("result_master_1to1.csv", index=False)
    a_df.to_csv("result_anomalies.csv", index=False)

