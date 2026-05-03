import streamlit as st
import requests
import pandas as pd
from datetime import datetime
import time

from config import FIB_JPY_API_URL

# ==========================================================
# CONFIG
# ==========================================================
API_URL = FIB_JPY_API_URL
REFRESH_INTERVAL = 120  # seconds

VALID_USERNAME = "OrivisAlpha"
VALID_PASSWORD = "Orivis"

# ==========================================================
# PAGE CONFIG
# ==========================================================
st.set_page_config(
    page_title="Orivis Alpha Dashboard - Fib_JPY",
    layout="wide"
)

# ==========================================================
# SESSION STATE INIT
# ==========================================================
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

# ==========================================================
# LOGIN FUNCTION
# ==========================================================
def login():
    st.title("🔐 Orivis Alpha Login")

    username = st.text_input("Username")
    password = st.text_input("Password", type="password")

    if st.button("Login"):
        if username == VALID_USERNAME and password == VALID_PASSWORD:
            st.session_state.logged_in = True
            st.success("Login successful")
            st.rerun()
        else:
            st.error("Invalid username or password")

# ==========================================================
# FETCH API DATA
# ==========================================================
def fetch_data():
    try:
        response = requests.get(API_URL, timeout=10)
        response.raise_for_status()
        data = response.json()
        return data
    except Exception as e:
        st.error(f"API Error: {e}")
        return None

# ==========================================================
# DASHBOARD
# ==========================================================
def dashboard():
    st.title("📊 Orivis Alpha – Live Signals (Fib_JPY)")

    st.caption("Auto-refreshes every 2 minutes")

    data = fetch_data()

    if data is None:
        st.warning("No data received")
        return

    timestamp = data.get("timestamp")
    if timestamp:
        ts = datetime.fromisoformat(timestamp)
        st.markdown(f"**Last Updated:** {ts.strftime('%Y-%m-%d %H:%M:%S')}")

    table = data.get("table", [])
    df = pd.DataFrame(table)

    if df.empty:
        st.warning("Empty signal table")
    else:
        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True
        )

    st.markdown("---")
    st.info("Next refresh in 2 minutes ⏳")
    time.sleep(REFRESH_INTERVAL)
    st.rerun()

# ==========================================================
# MAIN
# ==========================================================
if not st.session_state.logged_in:
    login()
else:
    dashboard()
