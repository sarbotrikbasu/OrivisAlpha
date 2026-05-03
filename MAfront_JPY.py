import streamlit as st
import pandas as pd
import requests
import time

from config import MA_JPY_API_URL

# ============================================
# CONFIG
# ============================================
API_URL = MA_JPY_API_URL
USERNAME = "OrivisAlpha"
PASSWORD = "Orivis"

st.set_page_config(page_title="Orivis Alpha MA Signals - JPY", layout="wide")

# ============================================
# LOGIN SYSTEM
# ============================================
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False


def login():
    st.title("Orivis Alpha Login")

    username = st.text_input("Username")
    password = st.text_input("Password", type="password")

    if st.button("Login"):
        if username == USERNAME and password == PASSWORD:
            st.session_state.logged_in = True
            st.success("Login successful")
            st.rerun()
        else:
            st.error("Invalid credentials")


# ============================================
# FETCH DATA
# ============================================
def fetch_data():
    try:
        response = requests.get(API_URL, timeout=10)
        if response.status_code != 200:
            st.error("API Error")
            return pd.DataFrame()

        json_data = response.json()
        if json_data.get("status") != "success":
            return pd.DataFrame()

        df = pd.DataFrame(json_data.get("data", []))
        df["Symbol"] = df["Symbol"].str.replace("m", "", regex=False)
        df = df[["Symbol", "Timeframe", "SMA50", "SMA100", "SMA200"]]
        df = df.sort_values(["Symbol", "Timeframe"])
        return df
    except Exception as e:
        st.error(f"Connection Error: {e}")
        return pd.DataFrame()


# ============================================
# MAIN DASHBOARD
# ============================================
def dashboard():
    st.title("Orivis Alpha MA Signal Dashboard - JPY")

    col1, col2 = st.columns([1, 1])
    auto_refresh = col1.checkbox("Auto Refresh (2 min)")
    refresh_btn = col2.button("Refresh Now")

    if auto_refresh:
        time.sleep(120)
        st.rerun()

    if refresh_btn:
        st.rerun()

    df = fetch_data()
    st.dataframe(df, use_container_width=True, hide_index=True)


# ============================================
# APP FLOW
# ============================================
if not st.session_state.logged_in:
    login()
else:
    dashboard()
