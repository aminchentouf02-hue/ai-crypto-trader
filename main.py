import streamlit as st
import ccxt
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime, timezone
import sqlite3
import time

# ============================================================
# CRYPTO SCALPER V3 - KRAKEN - PAPER TRADING ONLY
# Aucune clé API et aucun ordre réel ne sont utilisés.
# ============================================================

st.set_page_config(
    page_title="Crypto Scalper V3",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_FILE = "scalper_history.db"
SYMBOL = "BTC/USD"
TIMEFRAME = "5m"


def init_db():
    with sqlite3.connect(DB_FILE) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                opened_at TEXT,
                closed_at TEXT,
                side TEXT,
                entry REAL,
                exit REAL,
                amount REAL,
                pnl REAL,
                reason TEXT
            )
        """)


def save_trade(trade):
    with sqlite3.connect(DB_FILE) as con:
        con.execute(
            """INSERT INTO trades
            (opened_at, closed_at, side, entry, exit, amount, pnl, reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                trade["opened_at"], trade["closed_at"], trade["side"],
                trade["entry"], trade["exit"], trade["amount"],
                trade["pnl"], trade["reason"]
            ),
        )


def load_trades():
    with sqlite3.connect(DB_FILE) as con:
        return pd.read_sql_query("SELECT * FROM trades ORDER BY id DESC", con)


@st.cache_data(ttl=20)
def fetch_ohlcv(limit=720):
    exchange = ccxt.kraken({"enableRateLimit": True, "timeout": 20000})
    rows = exchange.fetch_ohlcv(SYMBOL, timeframe=TIMEFRAME, limit=limit)
    df = pd.DataFrame(
        rows, columns=["timestamp", "open", "high", "low", "close", "volume"]
    )
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df


def add_indicators(df):
    df = df.copy()
    df["ema_fast"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema_slow"] = df["close"].ewm(span=21, adjust=False).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    avg_loss = loss.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["rsi"] = (100 - 100 / (1 + rs)).fillna(50)
    df.loc[(avg_loss == 0) & (avg_gain > 0), "rsi"] = 100
    df.loc[(avg_gain == 0) & (avg_loss > 0), "rsi"] = 0

    # Confirmation 15 minutes construite à partir des bougies 5 minutes.
    indexed = df.set_index("timestamp")
    candles_15m = indexed["close"].resample("15min").last().dropna()
    ema9_15 = candles_15m.ewm(span=9, adjust=False).mean()
    ema21_15 = candles_15m.ewm(span=21, adjust=False).mean()
    confirm = pd.DataFrame({"ema9_15": ema9_15, "ema21_15": ema21_15})
    df = df.join(confirm.reindex(df["timestamp"], method="ffill").set_axis(df.index))
    return df


def get_signal(row):
    if pd.isna(row["ema_fast"]) or pd.isna(row["ema_slow"]) or pd.isna(row["rsi"]):
        return "ATTENTE"
    confirm_up = row["ema9_15"] > row["ema21_15"]
    confirm_down = row["ema9_15"] < row["ema21_15"]
    if row["ema_fast"] > row["ema_slow"] and confirm_up and 50 <= row["rsi"] <= 68:
        return "ACHAT"
    if row["ema_fast"] < row["ema_slow"] or row["rsi"] < 45 or confirm_down:
        return "VENTE"
    return "ATTENTE"


def empty_state():
    return {
        "cash": 500.0,
        "btc": 0.0,
        "entry": 0.0,
        "stop": 0.0,
        "target": 0.0,
        "amount": 0.0,
        "opened_at": None,
        "last_candle": None,
        "realized_pnl": 0.0,
        "trades": [],
    }


def close_position(state, price, reason, fee_rate, slippage):
    if state["btc"] <= 0:
        return
    exit_price = price * (1 - slippage)
    gross = state["btc"] * exit_price
    fee = gross * fee_rate
    proceeds = gross - fee
    pnl = proceeds - state["amount"]
    state["cash"] += proceeds
    state["realized_pnl"] += pnl
    trade = {
        "opened_at": state["opened_at"],
        "closed_at": datetime.now(timezone.utc).isoformat(),
        "side": "LONG",
        "entry": state["entry"],
        "exit": exit_price,
        "amount": state["btc"],
        "pnl": pnl,
        "reason": reason,
    }
    state["trades"].append(trade)
    save_trade(trade)
    state["btc"] = 0.0
    state["entry"] = state["stop"] = state["target"] = state["amount"] = 0.0
    state["opened_at"] = None


def open_position(state, price, risk_pct, max_order, fee_rate, slippage, stop_pct, target_pct):
    entry = price * (1 + slippage)
    risk_dollars = state["cash"] * risk_pct
    risk_amount = risk_dollars / (stop_pct / 100)
    spend = min(max_order, state["cash"], risk_amount)
    if spend <= 0:
        return
    fee = spend * fee_rate
    net_spend = spend - fee
    qty = net_spend / entry
    state["cash"] -= spend
    state["btc"] = qty
    state["entry"] = entry
    state["stop"] = entry * (1 - stop_pct / 100)
    state["target"] = entry * (1 + target_pct / 100)
    state["amount"] = spend
    state["opened_at"] = datetime.now(timezone.utc).isoformat()


def run_backtest(df, initial_cash, risk_pct, max_order, fee_rate, slippage, stop_pct, target_pct):
    cash = initial_cash
    btc = 0.0
    entry = stop = target = invested = 0.0
    trades = []
    equity = []
    data = df.dropna(subset=["ema_fast", "ema_slow", "rsi", "ema9_15", "ema21_15"]).reset_index(drop=True)

    for i in range(1, len(data)):
        row = data.iloc[i]
        previous = data.iloc[i - 1]
        price_open = float(row["open"])
        closed_this_candle = False

        if btc > 0:
            exit_price = None
            reason = None
            if float(row["low"]) <= stop:
                exit_price, reason = stop, "Stop-loss"
            elif float(row["high"]) >= target:
                exit_price, reason = target, "Take-profit"
            elif get_signal(previous) == "VENTE":
                exit_price, reason = price_open, "Signal vente"

            if exit_price is not None:
                executed_exit = exit_price * (1 - slippage)
                proceeds = btc * executed_exit * (1 - fee_rate)
                pnl = proceeds - invested
                cash += proceeds
                trades.append({"entry": entry, "exit": executed_exit, "pnl": pnl, "reason": reason})
                btc = 0.0
                entry = stop = target = invested = 0.0
                closed_this_candle = True

        if btc == 0 and not closed_this_candle and get_signal(previous) == "ACHAT":
            executed_entry = price_open * (1 + slippage)
            risk_dollars = cash * risk_pct
            spend = min(max_order, cash, risk_dollars / (stop_pct / 100))
            if spend > 0:
                qty = (spend * (1 - fee_rate)) / executed_entry
                cash -= spend
                btc = qty
                entry = executed_entry
                stop = entry * (1 - stop_pct / 100)
                target = entry * (1 + target_pct / 100)
                invested = spend

        equity.append(cash + btc * float(row["close"]))

    final_equity = cash + btc * float(data.iloc[-1]["close"]) if len(data) else cash
    equity_series = pd.Series(equity, dtype=float)
    if len(equity_series):
        peaks = equity_series.cummax()
        drawdown = ((equity_series - peaks) / peaks * 100).min()
    else:
        drawdown = 0.0
    wins = sum(1 for t in trades if t["pnl"] > 0)
    return {
        "final": final_equity,
        "profit": final_equity - initial_cash,
        "win_rate": (wins / len(trades) * 100) if trades else 0.0,
        "drawdown": float(drawdown),
        "trades": trades,
        "equity": equity_series,
    }


init_db()
if "paper" not in st.session_state:
    st.session_state.paper = empty_state()

state = st.session_state.paper

st.title("📈 Crypto Scalper V3")
st.caption("Kraken · BTC/USD · Scalping 5 min · Simulation uniquement")

with st.sidebar:
    st.header("⚙️ Réglages")
    st.info("Mode simulation : aucun ordre réel ne sera envoyé.")
    auto = st.toggle("Activer le trading automatique", value=False)
    refresh_seconds = st.slider("Actualisation (secondes)", 15, 120, 30, 5)
    risk_pct = st.slider("Risque par trade (%)", 0.1, 1.0, 0.5, 0.1) / 100
    max_order = st.number_input("Montant maximum par achat ($)", 10.0, 500.0, 100.0, 10.0)
    stop_pct = st.number_input("Stop-loss (%)", 0.1, 2.0, 0.5, 0.1)
    target_pct = st.number_input("Take-profit (%)", 0.1, 3.0, 0.8, 0.1)
    fee_pct = st.number_input("Frais estimés par côté (%)", 0.0, 1.0, 0.26, 0.01)
    slippage_pct = st.number_input("Slippage estimé (%)", 0.0, 0.5, 0.05, 0.01)
    if st.button("Réinitialiser le portefeuille virtuel", use_container_width=True):
        st.session_state.paper = empty_state()
        state = st.session_state.paper
        st.rerun()

fee_rate = fee_pct / 100
slippage = slippage_pct / 100

try:
    raw = fetch_ohlcv()
    df = add_indicators(raw)
    # La dernière bougie est généralement en cours : on ne l'utilise pas.
    closed = df.iloc[:-1].copy()
    if len(closed) < 40:
        st.error("Pas assez de bougies reçues pour calculer les indicateurs.")
        st.stop()

    latest = closed.iloc[-1]
    current_price = float(latest["close"])
    signal = get_signal(latest)
    candle_id = latest["timestamp"].isoformat()

    if auto and state["last_candle"] != candle_id:
        if state["btc"] > 0:
            if current_price <= state["stop"]:
                close_position(state, state["stop"], "Stop-loss", fee_rate, slippage)
            elif current_price >= state["target"]:
                close_position(state, state["target"], "Take-profit", fee_rate, slippage)
            elif signal == "VENTE":
                close_position(state, current_price, "Signal vente", fee_rate, slippage)
        elif signal == "ACHAT":
            open_position(state, current_price, risk_pct, max_order, fee_rate, slippage, stop_pct, target_pct)
        state["last_candle"] = candle_id

    portfolio_value = state["cash"] + state["btc"] * current_price
    total_pnl = portfolio_value - 500.0
    pnl_pct = total_pnl / 500.0 * 100

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Valeur du portefeuille", f"${portfolio_value:,.2f}", f"{pnl_pct:+.2f}%")
    c2.metric("Prix BTC/USD", f"${current_price:,.2f}")
    c3.metric("Solde disponible", f"${state['cash']:,.2f}")
    c4.metric("Profit réalisé", f"${state['realized_pnl']:+,.2f}")

    left, right = st.columns([2, 1])
    with left:
        st.subheader("Graphique BTC/USD")
        fig = go.Figure()
        fig.add_trace(go.Candlestick(
            x=closed["timestamp"], open=closed["open"], high=closed["high"],
            low=closed["low"], close=closed["close"], name="BTC/USD"
        ))
        fig.add_trace(go.Scatter(x=closed["timestamp"], y=closed["ema_fast"], name="EMA 9"))
        fig.add_trace(go.Scatter(x=closed["timestamp"], y=closed["ema_slow"], name="EMA 21"))
        fig.update_layout(height=480, xaxis_rangeslider_visible=False, margin=dict(l=10, r=10, t=30, b=10))
        st.plotly_chart(fig, use_container_width=True)

    with right:
        st.subheader("Signal du bot")
        if signal == "ACHAT":
            st.success("ACHAT détecté")
        elif signal == "VENTE":
            st.error("VENTE détectée")
        else:
            st.info("EN ATTENTE")
        st.metric("RSI 14", f"{latest['rsi']:.1f}")
        st.metric("EMA 9", f"${latest['ema_fast']:,.2f}")
        st.metric("EMA 21", f"${latest['ema_slow']:,.2f}")
        st.write("**Position :**", "Ouverte" if state["btc"] > 0 else "Aucune")
        if state["btc"] > 0:
            st.write(f"Entrée : ${state['entry']:,.2f}")
            st.write(f"Stop-loss : ${state['stop']:,.2f}")
            st.write(f"Take-profit : ${state['target']:,.2f}")

    st.subheader("Commandes manuelles (simulation)")
    buy_col, sell_col = st.columns(2)
    with buy_col:
        if st.button("Acheter virtuellement", use_container_width=True, disabled=state["btc"] > 0):
            open_position(state, current_price, risk_pct, max_order, fee_rate, slippage, stop_pct, target_pct)
            st.rerun()
    with sell_col:
        if st.button("Vendre la position virtuelle", use_container_width=True, disabled=state["btc"] <= 0):
            close_position(state, current_price, "Vente manuelle", fee_rate, slippage)
            st.rerun()

    st.subheader("Backtesting historique")
    hours = st.selectbox("Période à tester", [12, 24, 48, 60], index=2, format_func=lambda x: f"{x} dernières heures")
    if st.button("Lancer le backtest", type="primary"):
        test_df = closed.tail(min(len(closed), hours * 12))
        result = run_backtest(
            test_df, 500.0, risk_pct, max_order, fee_rate, slippage, stop_pct, target_pct
        )
        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Capital final", f"${result['final']:,.2f}")
        b2.metric("Profit net simulé", f"${result['profit']:+,.2f}")
        b3.metric("Trades clôturés", len(result["trades"]))
        b4.metric("Taux de réussite", f"{result['win_rate']:.1f}%")
        st.metric("Drawdown maximum", f"{result['drawdown']:.2f}%")
        if len(result["equity"]):
            eq_fig = go.Figure()
            eq_fig.add_trace(go.Scatter(y=result["equity"], mode="lines", name="Capital simulé"))
            eq_fig.update_layout(height=260, title="Évolution du capital pendant le backtest")
            st.plotly_chart(eq_fig, use_container_width=True)
        if result["trades"]:
            st.dataframe(pd.DataFrame(result["trades"]), use_container_width=True)
        else:
            st.info("Aucune transaction clôturée sur cette période.")

    st.subheader("Historique des transactions enregistrées")
    history = load_trades()
    if not history.empty:
        st.dataframe(history, use_container_width=True)
    else:
        st.caption("Aucune transaction enregistrée pour le moment.")

    st.caption(
        f"Dernière bougie clôturée : {latest['timestamp']} · "
        f"Actualisation automatique : {'activée' if auto else 'désactivée'}"
    )

    if auto:
        time.sleep(refresh_seconds)
        st.rerun()

except Exception as exc:
    st.error("Impossible de récupérer les données Kraken ou de mettre à jour le dashboard.")
    st.exception(exc)
    st.info("Vérifie la connexion Internet et réessaie dans quelques instants.")

st.warning(
    "Attention : ce programme est expérimental et fonctionne en simulation. "
    "Les résultats du backtest ne garantissent aucun bénéfice. "
    "L'application doit rester ouverte pour fonctionner ; les contrôles de stop-loss "
    "et take-profit ne sont pas exécutés par Kraken et ne sont pas surveillés en continu."
)
