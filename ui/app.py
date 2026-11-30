import streamlit as st
import pandas as pd
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from matching.matcher import run_matching

st.set_page_config(page_title="Сверка сделок", layout="wide")
st.title("🛠 Сквозной мэппинг сделок")

DATA_DIR = ROOT_DIR / "data" / "raw"


@st.cache_data(show_spinner="Выполняется алгоритм связывания данных...")
def load_and_process():
    try:
        fo1 = pd.read_csv(DATA_DIR / "FO1.csv")
        fo2 = pd.read_csv(DATA_DIR / "FO2.csv")
        bo1 = pd.read_csv(DATA_DIR / "BO1.csv")
        bo1_p = pd.read_csv(DATA_DIR / "BO1_portfolio.csv")
        bo2 = pd.read_csv(DATA_DIR / "BO2.csv")
        bo2_c = pd.read_csv(DATA_DIR / "BO2_cashflows.csv")
    except FileNotFoundError as e:
        st.error(f"Не найден файл: {e.filename}. Проверьте папку data/raw/")
        st.stop()

    master, anomalies, links, metrics = run_matching(fo1, fo2, bo1, bo1_p, bo2, bo2_c)
    return master, anomalies, links, metrics


with st.spinner("Загрузка..."):
    master_df, anomalies_df, links_df, metrics = load_and_process()

tab1, tab2 = st.tabs(["📊 Дашборд", "⚠️ Аномалии"])

with tab1:
    col1, col2, col3 = st.columns(3)
    col1.metric("Успешный мэппинг", f"{metrics['match_rate_percent']}%")
    col2.metric("Всего аномалий", metrics['anomalies_total_count'])
    col3.metric("Время обработки", f"{metrics['processing_time_sec']} сек")

with tab2:
    st.dataframe(anomalies_df, use_container_width=True)