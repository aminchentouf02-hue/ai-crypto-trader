
import streamlit as st
import ccxt
import pandas as pd
import numpy as np

st.set_page_config(page_title="AI Crypto Trader", layout="wide")

st.title("🤖 Mon Crypto Trader - Kraken")
st.caption("Simulation uniquement : aucun ordre réel n'est envoyé.")

# Connexion publique à Kraken
exchange = ccxt.kraken({"enableRateLimit": True})

@st.cache_data(ttl=60)
def get_market_data():
    candles = exchange.fetch_ohlcv(
        "BTC/USDT", timeframe="1h", limit=200
    )
    df = pd.DataFrame(
        candles,
        columns=["Time", "Open", "High", "Low", "Close", "Volume"]
    )
    df["EMA20"] = df["Close"].ewm(span=20, adjust=False).mean()
    df["EMA50"] = df["Close"].ewm(span=50, adjust=False).mean()

    delta = df["Close"].diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = gains.ewm(alpha=1/14, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1/14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["RSI"] = 100 - (100 / (1 + rs))
    df["RSI"] = df["RSI"].fillna(50)

    return df

# Portefeuille virtuel
if "cash" not in st.session_state:
    st.session_state.cash = 1000.0
if "btc" not in st.session_state:
    st.session_state.btc = 0.0
if "history" not in st.session_state:
    st.session_state.history = []

st.sidebar.header("⚙️ Simulation")
st.sidebar.write("Capital initial : 1 000 USDT")
buy_amount = st.sidebar.number_input(
    "Montant de l'achat simulé (USDT)",
    min_value=10.0,
    max_value=1000.0,
    value=100.0,
    step=10.0
)

if st.sidebar.button("Réinitialiser le portefeuille"):
    st.session_state.cash = 1000.0
    st.session_state.btc = 0.0
    st.session_state.history = []
    st.rerun()

try:
    df = get_market_data()
    price = float(df["Close"].iloc[-1])
    ema20 = float(df["EMA20"].iloc[-1])
    ema50 = float(df["EMA50"].iloc[-1])
    rsi = float(df["RSI"].iloc[-1])

    if ema20 > ema50 and rsi < 70:
        signal = "ACHAT"
    elif ema20 < ema50 and rsi > 30:
        signal = "VENTE"
    else:
        signal = "ATTENTE"

    st.subheader("📊 Marché BTC/USDT")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Prix BTC", f"{price:,.2f} USDT")
    c2.metric("EMA 20", f"{ema20:,.2f}")
    c3.metric("EMA 50", f"{ema50:,.2f}")
    c4.metric("RSI 14", f"{rsi:.1f}")

    st.subheader("Signal de stratégie")
    st.info(f"Signal actuel : **{signal}**")

    st.line_chart(df.set_index("Time")[["Close", "EMA20", "EMA50"]])

    # Valeur du portefeuille
    portfolio_value = st.session_state.cash + st.session_state.btc * price
    pnl = portfolio_value - 1000.0

    st.subheader("💰 Portefeuille virtuel")
    a, b, c, d = st.columns(4)
    a.metric("Solde USDT", f"{st.session_state.cash:.2f}")
    b.metric("Solde BTC", f"{st.session_state.btc:.8f}")
    c.metric("Valeur totale", f"{portfolio_value:.2f} USDT")
    d.metric("Gain / Perte", f"{pnl:+.2f} USDT")

    st.caption("Frais simulés : 0,26 % par transaction.")

    col_buy, col_sell = st.columns(2)

    with col_buy:
        if st.button("🟢 Simuler un achat"):
            if st.session_state.cash >= buy_amount:
                fee = buy_amount * 0.0026
                btc_bought = (buy_amount - fee) / price
                st.session_state.cash -= buy_amount
                st.session_state.btc += btc_bought
                st.session_state.history.append({
                    "Opération": "ACHAT",
                    "Prix BTC": price,
                    "Quantité BTC": btc_bought,
                    "Montant USDT": buy_amount,
                    "Frais USDT": fee
                })
                st.success("Achat simulé effectué !")
                st.rerun()
            else:
                st.error("Solde USDT insuffisant.")

    with col_sell:
        if st.button("🔴 Simuler une vente"):
            if st.session_state.btc > 0:
                gross = st.session_state.btc * price
                fee = gross * 0.0026
                received = gross - fee
                sold = st.session_state.btc
                st.session_state.cash += received
                st.session_state.btc = 0.0
                st.session_state.history.append({
                    "Opération": "VENTE",
                    "Prix BTC": price,
                    "Quantité BTC": sold,
                    "Montant USDT": received,
                    "Frais USDT": fee
                })
                st.success("Vente simulée effectuée !")
                st.rerun()
            else:
                st.warning("Tu ne possèdes pas encore de BTC virtuel.")

    st.subheader("📜 Historique des transactions")
    if st.session_state.history:
        st.dataframe(
            pd.DataFrame(st.session_state.history),
            use_container_width=True
        )
    else:
        st.write("Aucune transaction simulée pour le moment.")

    st.caption(
        "Attention : le portefeuille est conservé dans la session "
        "et peut être réinitialisé si l'application redémarre."
    )

except Exception as e:
    st.error("Impossible de récupérer les données Kraken.")
    st.write(str(e))
    st.info("Réessaie un peu plus tard.")


