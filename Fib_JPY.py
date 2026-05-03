import MetaTrader5 as mt5
import pandas as pd
import numpy as np
from datetime import datetime
import threading
from contextlib import asynccontextmanager
from fastapi import FastAPI

from config import DEFAULT_LOGIN, DEFAULT_PASSWORD, DEFAULT_SERVER, FIB_JPY_SYMBOLS, TIMEFRAMES as ENV_TIMEFRAMES, FIB_KEYS as CONFIG_FIB_KEYS

# ==========================================================
# FASTAPI INIT (Moved after lifespan definition)
# ==========================================================
lock = threading.Lock()
stop_event = threading.Event()
strategy_thread = None
mt5_initialized = False

# SAFE INITIAL STATE
latest_output = {
    "timestamp": None,
    "table": []
}

# ==========================================================
# MT5 CREDENTIALS
# ==========================================================

# ==========================================================
# CONFIG
# ==========================================================
SYMBOLS = FIB_JPY_SYMBOLS
TIMEFRAME_MAP = {
    "5m": mt5.TIMEFRAME_M5,
    "15m": mt5.TIMEFRAME_M15,
    "1h": mt5.TIMEFRAME_H1,
    "1d": mt5.TIMEFRAME_D1
}
TIMEFRAMES = {name: TIMEFRAME_MAP[name] for name in ENV_TIMEFRAMES}

FIB_KEYS = CONFIG_FIB_KEYS

# ==========================================================
# MT5 INITIALIZATION
# ==========================================================
def initialize_mt5():
    global mt5_initialized

    if mt5_initialized:
        return

    if not mt5.initialize():
        raise RuntimeError("MT5 initialize() failed")

    if not mt5.login(
        int(DEFAULT_LOGIN),
        DEFAULT_PASSWORD,
        DEFAULT_SERVER
    ):
        mt5.shutdown()
        raise RuntimeError("MT5 login failed")

    for symbol in SYMBOLS:
        if not mt5.symbol_select(symbol, True):
            print(f"WARNING: Failed to select {symbol}")

    mt5_initialized = True
    print("MT5 initialized, logged in, symbols selected")

# ==========================================================
# CORE STRATEGY
# ==========================================================
def calculate_fib_signal(symbol, timeframe):

    latest_rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, 2)
    if latest_rates is None or len(latest_rates) < 2:
        raise RuntimeError("Unable to fetch candles")

    END_DT = pd.to_datetime(latest_rates[-1]["time"], unit="s", utc=True)
    START_DT = END_DT - pd.Timedelta(days=7)

    rates = mt5.copy_rates_range(symbol, timeframe, START_DT, END_DT)
    if rates is None or len(rates) < 5:
        raise RuntimeError("Not enough data")

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(None)
    df.reset_index(drop=True, inplace=True)

    df["ind"] = ((df["close"] - df["open"]) / df["open"]) * 100
    df["cum"] = df["ind"].cumsum()
    df["mid"] = df["cum"] / 2
    df["X"] = df["cum"].diff()

    df["isRedLocal"] = False
    for i in range(1, len(df)):
        X = df.loc[i, "X"]
        prev_mid = df.loc[i - 1, "mid"]
        if pd.notna(X) and pd.notna(prev_mid):
            if (
                ((X > 0 and prev_mid < 0) or
                 (X < 0 and prev_mid > 0))
                and abs(X) > abs(prev_mid)
            ):
                df.loc[i, "isRedLocal"] = True

    reference_tables = {}

    for ref_idx in range(len(df) - 1):
        rows, cum_val, prev_mid, prev_cum = [], None, None, None

        for i in range(ref_idx, len(df)):
            ind = df.loc[i, "ind"]
            cum_val = ind if cum_val is None else cum_val + ind
            mid = cum_val / 2
            red = False

            if prev_mid is not None:
                X = cum_val - prev_cum
                if (
                    ((X > 0 and prev_mid < 0) or
                     (X < 0 and prev_mid > 0))
                    and abs(X) > abs(prev_mid)
                ):
                    red = True

            rows.append({
                "calc_time": df.loc[i, "time"],
                "Cum": cum_val,
                "Mid": mid,
                "RedLocal": red
            })

            prev_cum, prev_mid = cum_val, mid

        reference_tables[df.loc[ref_idx, "time"]] = pd.DataFrame(rows)

    final_signal_df = pd.DataFrame([
        {
            "ref_datetime": ref_time,
            "finalGreen": not ref_df.iloc[1:]["RedLocal"].any()
        }
        for ref_time, ref_df in reference_tables.items()
    ])

    if final_signal_df.empty or not final_signal_df["finalGreen"].any():
        return {k: 0 for k in FIB_KEYS}, None

    trend_start = final_signal_df.loc[
        final_signal_df["finalGreen"], "ref_datetime"
    ].iloc[0]

    start_idx = df.index[df["time"] == trend_start][0]

    df_after = df.loc[start_idx:].copy()
    df_after["cum_from_start"] = df_after["ind"].cumsum()

    max_idx = df_after["cum_from_start"].abs().idxmax()

    Trend_Direction = (
        "Uptrend"
        if df.loc[max_idx, "close"] > df.loc[start_idx, "close"]
        else "Downtrend"
    )

    FIB_RATIOS = {
        "Fib1": 0.236,
        "Fib2": 0.382,
        "Fib3": 0.5,
        "Fib4": 0.618,
        "Fib5": 0.786
    }

    start_row = df.loc[start_idx]
    max_row = df.loc[max_idx]

    if Trend_Direction == "Uptrend":
        high, low = max_row["high"], start_row["low"]
        rng = high - low
        fib_levels = {k: high - v * rng for k, v in FIB_RATIOS.items()}
    else:
        high, low = start_row["high"], max_row["low"]
        rng = high - low
        fib_levels = {k: low + v * rng for k, v in FIB_RATIOS.items()}

    fib_signal = {k: 0 for k in FIB_KEYS}

    n2 = df.iloc[-3]
    n1 = df.iloc[-2]

    fib_name, fib_price = min(
        fib_levels.items(),
        key=lambda x: abs(n2["close"] - x[1])
    )

    if Trend_Direction == "Uptrend":
        if (
            n2["close"] < n2["open"] and
            abs(n2["close"] - fib_price) <= 0.0005 * fib_price and
            n1["close"] > n1["open"] and
            n1["close"] > n2["close"]
        ):
            fib_signal[fib_name] = 1
    else:
        if (
            n2["close"] > n2["open"] and
            abs(n2["close"] - fib_price) <= 0.0005 * fib_price and
            n1["close"] < n1["open"] and
            n1["close"] < n2["close"]
        ):
            fib_signal[fib_name] = 1

    trend_info = {
        "TrendStart": str(df.loc[start_idx, "time"]),
        "TrendEnd": str(df.loc[max_idx, "time"]),
        "TrendDirection": Trend_Direction
    }

    return fib_signal, trend_info

# ==========================================================
# STRATEGY LOOP
# ==========================================================
def run_strategy(stop_event):
    global latest_output

    while not stop_event.is_set():
        rows = []

        for symbol in SYMBOLS:
            for tf_name, tf in TIMEFRAMES.items():
                try:
                    fib, trend_info = calculate_fib_signal(symbol, tf)

                    row = {
                        "Symbol": symbol.replace("m", ""),
                        "Timeframe": tf_name,
                        **fib
                    }

                    if any(v == 1 for v in fib.values()) and trend_info:
                        row.update(trend_info)

                except Exception:
                    row = {
                        "Symbol": symbol.replace("m", ""),
                        "Timeframe": tf_name,
                        **{k: 0 for k in FIB_KEYS}
                    }

                rows.append(row)

        with lock:
            latest_output = {
                "timestamp": datetime.utcnow().isoformat(),
                "table": rows
            }

        stop_event.wait(120)

# ==========================================================
# LIFESPAN HANDLER (FastAPI modern approach)
# ==========================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    global strategy_thread

    try:
        initialize_mt5()
    except Exception as e:
        print(f"MT5 INIT FAILED: {e}")

    stop_event.clear()

    strategy_thread = threading.Thread(
        target=run_strategy,
        args=(stop_event,),
        daemon=True
    )
    strategy_thread.start()
    print("Strategy thread started")
    yield
    stop_event.set()
    if strategy_thread:
        strategy_thread.join(timeout=5)
    print("Strategy thread stopped")

# ==========================================================
# FASTAPI APP WITH LIFESPAN
# ==========================================================
app = FastAPI(title="MT5 Multi-Symbol Strategy API - Fib_JPY", lifespan=lifespan)

# ==========================================================
# API ENDPOINT
# ==========================================================
@app.get("/signal")
def get_signal():
    with lock:
        return {
            "status": "ok" if latest_output["table"] else "warming_up",
            "timestamp": latest_output["timestamp"],
            "table": latest_output["table"]
        }

@app.post("/stop")
def stop_strategy():
    stop_event.set()
    return {"status": "stopped"}
