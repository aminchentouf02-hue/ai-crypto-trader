import streamlit as st
import ccxt
import pandas as pd
import numpy as np
from datetime import datetime, timezone

st.set_page_config(page_title="AI Crypto Trader", page_icon="🤖", layout="wide")

st.title("🤖 AI Crypto Trader")
st.caption("Prototype de simulation — Binance Spot • Aucun ordre réel n'est envoyé")

# --- Sidebar controls ---
st.sidebar.header("Configuration")
symbol = st.sidebar.selectbox("Paire", ["BTC/USDT", "ETH/USDT"])
timeframe = st.sidebar.selectbox("Unité de temps", ["15m", "1h", "4h", "1d"], index=1)
initial_cash = st.sidebar.number_input("Capital virtuel (USDT)", min_value=50.0, max_value=5000.0, value=200.0, step=50.0)
risk_pct = st.sidebar.slider("Risque théorique par position (%)", 0.1, 2.0, 0.5, 0.1)
refresh = st.sidebar.button("Actualiser les données")

@st.cache_data(ttl=60)
def get_market_data(pair, tf):
    exchange = ccxt.binance({"enableRateLimit": True})
    candles = exchange.fetch_ohlcv(pair, timeframe=tf, limit=250)
    df = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df

def add_indicators(df):
    d = df.copy()
    d["ema20"] = d["close"].ewm(span=20, adjust=False).mean()
    d["ema50"] = d["close"].ewm(span=50, adjust=False).mean()
    delta = d["close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    d["rsi"] = 100 - (100 / (1 + rs))
    d["rsi"] = d["rsi"].fillna(50)
    d["volume_avg"] = d["volume"].rolling(20).mean()
    d["volume_ok"] = d["volume"] >= d["volume_avg"]
    return d

try:
    if refresh:
        st.cache_data.clear()
    raw = get_market_data(symbol, timeframe)
    data = add_indicators(raw)
    last = data.iloc[-1]
    prev = data.iloc[-2]
    price = float(last["close"])

    # Transparent rule-based signal; not a trained AI model.
    bullish = last["ema20"] > last["ema50"] and last["rsi"] >= 50 and last["rsi"] <= 68 and bool(last["volume_ok"])
    bearish = last["ema20"] < last["ema50"] and last["rsi"] < 48
    signal = "ACHAT (simulation)" if bullish else ("VENTE / ATTENDRE" if bearish else "NEUTRE")

    c1, c2, c3 = st.columns(3)
    c1.metric("Dernier cours", f"{price:,.2f} USDT")
    c2.metric("RSI 14", f"{last['rsi']:.1f}")
    c3.metric("Signal", signal)

    st.subheader("Analyse du marché")
    chart_df = data.set_index("timestamp")[["close", "ema20", "ema50"]].tail(120)
    st.line_chart(chart_df, height=300)

    st.subheader("Indicateurs")
    st.write({
        "EMA 20": round(float(last["ema20"]), 4),
        "EMA 50": round(float(last["ema50"]), 4),
        "RSI 14": round(float(last["rsi"]), 2),
        "Volume supérieur à sa moyenne": bool(last["volume_ok"]),
        "Dernière bougie UTC": str(last["timestamp"])
    })

    st.subheader("Règles de simulation")
    st.info(
        "Signal d'achat si EMA20 > EMA50, RSI entre 50 et 68 et volume au-dessus "
        "de sa moyenne. Signal de vente/attente si EMA20 < EMA50 et RSI < 48. "
        "Sinon, le bot reste neutre. Ce sont des règles de démonstration, pas une IA entraînée."
    )
    risk_amount = initial_cash * risk_pct / 100
    st.metric("Risque théorique par trade", f"{risk_amount:.2f} USDT")
    st.caption("Le risque théorique n'est pas une perte maximale garantie. Les frais, le glissement et les gaps peuvent augmenter les pertes.")

    st.subheader("Données récentes")
    st.dataframe(data[["timestamp", "close", "ema20", "ema50", "rsi", "volume"]].tail(10), use_container_width=True)

except Exception as e:
    st.error("Impossible de récupérer les données Binance pour le moment.")
    st.caption("Vérifie ta connexion internet ou réessaie dans quelques instants.")
    st.code(str(e))

st.divider()
st.caption("Prototype éducatif. Pas de conseil financier. Pas de connexion API privée, pas de clés API, pas de dépôt et aucun ordre réel.")
