from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import MetaTrader5 as mt5
import pandas as pd
import numpy as np
import os
from datetime import datetime

from config import DEFAULT_LOGIN, DEFAULT_PASSWORD, DEFAULT_SERVER, FIB_JPY_SYMBOLS, TIMEFRAMES as ENV_TIMEFRAMES

# Configuration constants
SYMBOLS = FIB_JPY_SYMBOLS

TIMEFRAME_MAP = {
    "5m": mt5.TIMEFRAME_M5,
    "15m": mt5.TIMEFRAME_M15,
    "1h": mt5.TIMEFRAME_H1,
    "1d": mt5.TIMEFRAME_D1
}
TIMEFRAMES = {
    name: TIMEFRAME_MAP[name]
    for name in ENV_TIMEFRAMES
    if name in TIMEFRAME_MAP
}

class TradingEngine:
    def __init__(self):
        self.connected = False
        self.connect()

    def connect(self):
        """Initializes connection to MetaTrader 5"""
        kwargs = {}
        mt5_path = os.getenv('MT5_PATH')
        if mt5_path:
            kwargs['path'] = mt5_path
        mt5_login = DEFAULT_LOGIN
        if mt5_login:
            kwargs['login'] = int(mt5_login)
        mt5_password = DEFAULT_PASSWORD
        if mt5_password:
            kwargs['password'] = mt5_password
        mt5_server = DEFAULT_SERVER
        if mt5_server:
            kwargs['server'] = mt5_server

        if not mt5.initialize(**kwargs):
            print("initialize() failed, error code =", mt5.last_error())
            self.connected = False
            return False
        else:
            print("MetaTrader5 package version:", mt5.__version__)
            self.connected = True
            return True

    def shutdown(self):
        mt5.shutdown()
        self.connected = False

    def get_data(self, symbol, timeframe, n_candles=250):
        """Fetches historical data for a symbol"""
        if not self.connected:
            if not self.connect():
                return None

        if not mt5.symbol_select(symbol, True):
            print(f"Failed to select {symbol}, it might not exist")
            return None

        rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, n_candles)
        if rates is None or len(rates) == 0:
            print(f"Failed to get data for {symbol}")
            return None

        df = pd.DataFrame(rates)
        df['time'] = pd.to_datetime(df['time'], unit='s')
        return df[['time', 'close']]

    def calculate_smas(self, df):
        """Calculates SMA 21, 50, 100, 200"""
        if df is None or df.empty:
            return None

        df['SMA21'] = df['close'].rolling(window=21).mean()
        df['SMA50'] = df['close'].rolling(window=50).mean()
        df['SMA100'] = df['close'].rolling(window=100).mean()
        df['SMA200'] = df['close'].rolling(window=200).mean()

        return df.iloc[-1]

    def check_condition(self, sma21, target_sma):
        if sma21 == 0 or pd.isna(sma21) or pd.isna(target_sma):
            return 0

        val = abs((sma21 - target_sma) / sma21)
        return 1 if val <= 0.001 else 0

    def get_signals(self):
        results = []

        for symbol in SYMBOLS:
            for tf_name, tf_value in TIMEFRAMES.items():
                df = self.get_data(symbol, tf_value)

                if df is not None:
                    latest = self.calculate_smas(df)

                    if latest is not None:
                        sma21 = latest['SMA21']
                        sma50 = latest['SMA50']
                        sma100 = latest['SMA100']
                        sma200 = latest['SMA200']

                        sig50 = self.check_condition(sma21, sma50)
                        sig100 = self.check_condition(sma21, sma100)
                        sig200 = self.check_condition(sma21, sma200)

                        results.append({
                            "Symbol": symbol,
                            "Timeframe": tf_name,
                            "SMA50": sig50,
                            "SMA100": sig100,
                            "SMA200": sig200,
                            "Last Close": round(latest['close'], 5),
                            "Time": latest['time'].strftime('%Y-%m-%d %H:%M')
                        })
                    else:
                        results.append({
                            "Symbol": symbol,
                            "Timeframe": tf_name,
                            "SMA50": -1,
                            "SMA100": -1,
                            "SMA200": -1,
                            "Error": "Calc Failed"
                        })
                else:
                    results.append({
                        "Symbol": symbol,
                        "Timeframe": tf_name,
                        "SMA50": -1,
                        "SMA100": -1,
                        "SMA200": -1,
                        "Error": "No Data"
                    })

        return results

engine = TradingEngine()

app = FastAPI(title="MT5 SMA Signal API - MA_JPY")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

@app.get("/")
def home():
    return {"message": "MT5 Signal API is running"}

@app.get("/signals")
def get_signals():
    try:
        data = engine.get_signals()
        return {"status": "success", "data": data}
    except Exception as e:
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8005)
