
import streamlit as st
import ccxt
import pandas as pd
import numpy as np

st.set_page_config(page_title="Crypto Trader", layout="wide")
st.title("🤖 Crypto Trader - Kraken")
st.caption("Simulation uniquement : aucun ordre réel.")

exchange = ccxt.kraken({"enableRateLimit": True})

@st.cache_data(ttl=60)
def get_market_data():
    candles = exchange.fetch_ohlcv("BTC/USDT", "1h", limit=200)
    df = pd.DataFrame(candles, columns=[
        "Time", "Open", "High", "Low", "Close", "Volume"
    ])
    df["EMA20"] = df["Close"].ewm(span=20, adjust=False).mean()
    df["EMA50"] = df["Close"].ewm(span=50, adjust=False).mean()

    delta = df["Close"].diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = gains.ewm(alpha=1/14, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1/14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["RSI"] = (100 - 100 / (1 + rs)).fillna(50)
    return df

# Portefeuille virtuel
if "cash" not in st.session_state:
    st.session_state.cash = 1000.0
if "btc" not in st.session_state:
    st.session_state.btc = 0.0
if "entry_price" not in st.session_state:
    st.session_state.entry_price = 0.0
if "history" not in st.session_state:
    st.session_state.history = []
if "auto_mode" not in st.session_state:
    st.session_state.auto_mode = False
if "last_auto_candle" not in st.session_state:
    st.session_state.last_auto_candle = None

st.sidebar.header("⚙️ Réglages")

buy_amount = st.sidebar.number_input(
    "Montant par achat (USDT)",
    min_value=10.0,
    max_value=1000.0,
    value=100.0,
    step=10.0
)

stop_loss = st.sidebar.number_input(
    "Stop-loss (%)", min_value=0.5,
    max_value=20.0, value=2.0, step=0.5
)

take_profit = st.sidebar.number_input(
    "Take-profit (%)", min_value=0.5,
    max_value=50.0, value=4.0, step=0.5
)

st.session_state.auto_mode = st.sidebar.toggle(
    "🤖 Activer le mode automatique",
    value=st.session_state.auto_mode
)

if st.sidebar.button("Réinitialiser le portefeuille"):
    st.session_state.cash = 1000.0
    st.session_state.btc = 0.0
    st.session_state.entry_price = 0.0
    st.session_state.history = []
    st.session_state.last_auto_candle = None
    st.session_state.auto_mode = False
    st.rerun()

def buy(amount, price, mode):
    amount = min(amount, st.session_state.cash)
    if amount < 10:
        return

    fee = amount * 0.0026
    quantity = (amount - fee) / price
    old_btc = st.session_state.btc
    old_entry = st.session_state.entry_price

    if old_btc == 0:
        st.session_state.entry_price = price
    else:
        st.session_state.entry_price = (
            old_btc * old_entry + quantity * price
        ) / (old_btc + quantity)

    st.session_state.cash -= amount
    st.session_state.btc += quantity

    st.session_state.history.append({
        "Mode": mode,
        "Opération": "ACHAT",
        "Prix BTC": price,
        "Quantité BTC": quantity,
        "Montant USDT": amount,
        "Frais USDT": fee
    })

def sell(price, mode, reason):
    quantity = st.session_state.btc
    if quantity <= 0:
        return

    gross = quantity * price
    fee = gross * 0.0026
    received = gross - fee

    st.session_state.cash += received
    st.session_state.btc = 0.0
    st.session_state.entry_price = 0.0

    st.session_state.history.append({
        "Mode": mode,
        "Opération": "VENTE - " + reason,
        "Prix BTC": price,
        "Quantité BTC": quantity,
        "Montant USDT": received,
        "Frais USDT": fee
    })

try:
    df = get_market_data()
    price = float(df["Close"].iloc[-1])
    ema20 = float(df["EMA20"].iloc[-1])
    ema50 = float(df["EMA50"].iloc[-1])
    rsi = float(df["RSI"].iloc[-1])
    candle_time = int(df["Time"].iloc[-1])

    if ema20 > ema50 and rsi < 70:
        signal = "ACHAT"
    elif ema20 < ema50 and rsi > 30:
        signal = "VENTE"
    else:
        signal = "ATTENTE"

    st.subheader("📊 Marché BTC/USDT")
    a, b, c, d = st.columns(4)
    a.metric("Prix BTC", f"{price:,.2f} USDT")
    b.metric("EMA 20", f"{ema20:,.2f}")
    c.metric("EMA 50", f"{ema50:,.2f}")
    d.metric("RSI 14", f"{rsi:.1f}")

    st.info(f"Signal actuel : {signal}")
    st.line_chart(df.set_index("Time")[["Close", "EMA20", "EMA50"]])

    # Vérification des protections
    protection = "Aucune position ouverte"

    if st.session_state.btc > 0:
        entry = st.session_state.entry_price
        variation = (price / entry - 1) * 100

        if variation <= -stop_loss:
            sell(price, "PROTECTION", "STOP-LOSS")
            st.warning("Stop-loss déclenché : vente virtuelle.")
            protection = "Stop-loss déclenché"

        elif variation >= take_profit:
            sell(price, "PROTECTION", "TAKE-PROFIT")
            st.success("Take-profit déclenché : vente virtuelle.")
            protection = "Take-profit déclenché"

        else:
            protection = f"Position : {variation:+.2f} %"

    # Mode automatique : une décision par bougie
    if st.session_state.auto_mode:
        if st.session_state.last_auto_candle != candle_time:
            if signal == "ACHAT" and st.session_state.btc == 0:
                buy(buy_amount, price, "AUTO")
            elif signal == "VENTE" and st.session_state.btc > 0:
                sell(price, "AUTO", "SIGNAL")
            st.session_state.last_auto_candle = candle_time

        st.success("Mode automatique activé - simulation uniquement")
    else:
        st.warning("Mode automatique désactivé")

    st.subheader("🛡️ Protection du portefeuille")
    st.write(f"Stop-loss : -{stop_loss:.1f} %")
    st.write(f"Take-profit : +{take_profit:.1f} %")
    st.write(protection)

    st.subheader("🎮 Transactions manuelles")
    left, right = st.columns(2)

    with left:
        if st.button("🟢 Simuler un achat manuel"):
            buy(buy_amount, price, "MANUEL")
            st.rerun()

    with right:
        if st.button("🔴 Simuler une vente manuelle"):
            sell(price, "MANUEL", "MANUELLE")
            st.rerun()

    total = st.session_state.cash + st.session_state.btc * price
    pnl = total - 1000.0

    st.subheader("💰 Portefeuille virtuel")
    a, b, c, d = st.columns(4)
    a.metric("Solde USDT", f"{st.session_state.cash:.2f}")
    b.metric("Solde BTC", f"{st.session_state.btc:.8f}")
    c.metric("Valeur totale", f"{total:.2f} USDT")
    d.metric("Gain / Perte", f"{pnl:+.2f} USDT")

    st.subheader("📜 Historique")
    if st.session_state.history:
        st.dataframe(
            pd.DataFrame(st.session_state.history),
            use_container_width=True
        )
    else:
        st.write("Aucune transaction.")

    st.caption(
        "Simulation pédagogique. Les protections sont vérifiées "
        "lors des actualisations de l'application. Elles ne garantissent "
        "pas une vente au seuil exact. Le portefeuille peut être perdu "
        "au redémarrage."
    )

except Exception as error:
    st.error("Erreur de récupération des données Kraken.")
    st.write(str(error))


