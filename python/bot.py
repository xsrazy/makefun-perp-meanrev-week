#!/usr/bin/env python3
"""Perp Meanrev Capital - live bot for predicted-perps-week-01.

Strategy P1 (mean reversion on crypto perpetuals, long and short):
  every 12 hours, per symbol, dev = price / EMA48(1h closes) - 1 and
  target weight = clamp(-3 * dev, -8%, +8%) of equity, deadband 1%.
  Rebalance only when the change exceeds 0.5% of equity per symbol.

Guards:
  total -1.5%  -> flatten, pause entries 24h, then cap halved (4%)
  daily +0.70% -> flatten and lock for the rest of the UTC day
  daily giveback 0.20% after a +0.35% daily peak -> flatten and lock
  total +2%    -> cap halved;  total +4% -> flatten and stop
  3 Jan 2027: stop entries 04:48 WIB, flatten from 05:48 WIB,
  target zero by 06:18 WIB (deadline 06:48 WIB).

Prices come from Coinbase public 1h candles (predicted.gg serves no
quotes). Orders go to https://api.predicted.gg, perpetuals only
(<BASE>-PERP.HYPERLIQUID, asset_class crypto), each tagged
mf1.<commit8>.<n> with a persistent counter. State is restart-safe.
Standard library only; HTTP goes through curl.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
BOT_HOME = os.environ.get("BOT_HOME", os.path.dirname(os.path.abspath(__file__)))
STATE_FILE = os.path.join(BOT_HOME, "bot-state.json")
LOG_FILE = os.path.join(BOT_HOME, "bot.log")
SECRET_FILE = os.environ.get("SECRET_FILE", "")

SYMBOLS = {
    "BTC": ("BTC-PERP.HYPERLIQUID", "BTC-USD", 0.00001),
    "ETH": ("ETH-PERP.HYPERLIQUID", "ETH-USD", 0.0001),
    "SOL": ("SOL-PERP.HYPERLIQUID", "SOL-USD", 0.01),
}
CAP = 0.08
DEADBAND = 0.01
REBAL_MIN = 0.005
EVAL_EVERY = 12 * 3600
POLL = 60
# 2027-01-03 WIB schedule expressed in UTC
STOP_ENTRY = datetime(2027, 1, 2, 21, 48, tzinfo=timezone.utc)
FLATTEN_FROM = datetime(2027, 1, 2, 22, 48, tzinfo=timezone.utc)
ZERO_BY = datetime(2027, 1, 2, 23, 18, tzinfo=timezone.utc)
DEADLINE = datetime(2027, 1, 2, 23, 48, tzinfo=timezone.utc)


def log(msg):
    stamp = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S WIB")
    line = f"[{stamp}] {msg}"
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")


def api_key():
    if os.environ.get("CT_API_KEY"):
        return os.environ["CT_API_KEY"]
    with open(SECRET_FILE) as f:
        return json.load(f)["api_key"]


KEY = None


def http(method, url, body=None, auth=False):
    cmd = ["curl", "-sS", "-m", "30", "-w", "\n%{http_code}", "-X", method]
    if auth:
        cmd += ["-H", f"Authorization: Bearer {KEY}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    text, _, code = r.stdout.rpartition("\n")
    try:
        data = json.loads(text) if text else {}
    except json.JSONDecodeError:
        data = {"raw": text[:300]}
    return int(code or 0), data


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(st):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_FILE)


def ema48(closes):
    if len(closes) < 48:
        return None
    k = 2.0 / 49.0
    value = sum(closes[:48]) / 48.0
    for price in closes[48:]:
        value = price * k + value * (1 - k)
    return value


def fetch_signal():
    """Return {base: (price, dev)} from Coinbase 1h candles, or None."""
    out = {}
    for base, (_, product, _) in SYMBOLS.items():
        code, data = http(
            "GET",
            f"https://api.exchange.coinbase.com/products/{product}/candles?granularity=3600",
        )
        if code != 200 or not isinstance(data, list) or len(data) < 60:
            log(f"feed {product} failed http={code}")
            return None
        rows = sorted(data, key=lambda r: r[0])  # [time, low, high, open, close, vol]
        closes = [float(r[4]) for r in rows]
        price = closes[-1]
        ref = ema48(closes)
        if not ref:
            return None
        out[base] = (price, price / ref - 1.0)
    return out


def position_map():
    code, data = http("GET", f"{API}/v1/positions", auth=True)
    if code != 200:
        log(f"positions http={code} {str(data)[:200]}")
        return None
    pos = {}
    for item in data.get("items", []):
        symbol = item.get("symbol", "")
        qty = None
        for field in ("qty", "quantity", "position_qty", "net_qty", "size"):
            if item.get(field) is not None:
                qty = float(item[field])
                break
        if qty is None:
            continue
        side = str(item.get("side", "")).lower()
        if side in ("short", "sell") and qty > 0:
            qty = -qty
        pos[symbol] = qty
    return pos


def place_order(st, symbol, side, qty, why):
    st["seq"] = st.get("seq", 0) + 1
    save_state(st)  # counter persisted before the order leaves
    client_id = f"mf1.{COMMIT8}.{st['seq']}"
    body = {
        "symbol": symbol,
        "asset_class": "crypto",
        "side": side,
        "type": "market",
        "qty": repr(qty),
        "time_in_force": "gtc",
        "client_order_id": client_id,
    }
    code, data = http("POST", f"{API}/v1/orders", body, auth=True)
    order = data.get("order", data) if isinstance(data, dict) else {}
    log(
        f"order {client_id} {side} {qty} {symbol} ({why}) http={code} "
        f"status={order.get('status')} filled={order.get('filled_qty')} "
        f"{'' if code < 300 else str(data)[:250]}"
    )
    return code < 300


def flatten(st, pos, why):
    done = True
    for base, (symbol, _, step) in SYMBOLS.items():
        qty = pos.get(symbol, 0.0)
        if abs(qty) < step / 2:
            continue
        side = "sell" if qty > 0 else "buy"
        if not place_order(st, symbol, side, round(abs(qty), 8), why):
            done = False
    return done


def targets_from_signal(signal, scale):
    targets = {}
    for base, (price, dev) in signal.items():
        weight = max(-CAP, min(CAP, -3.0 * dev)) * scale
        if abs(weight) < DEADBAND:
            weight = 0.0
        targets[base] = weight
    return targets


def rebalance(st, signal, targets, equity, pos):
    for base, (symbol, _, step) in SYMBOLS.items():
        price = signal[base][0]
        want_usd = targets[base] * equity
        have_usd = pos.get(symbol, 0.0) * price
        delta = want_usd - have_usd
        if abs(delta) < REBAL_MIN * equity:
            continue
        qty = round(abs(delta) / price / step) * step
        qty = round(qty, 8)
        if qty < step:
            continue
        side = "buy" if delta > 0 else "sell"
        place_order(st, symbol, side, qty, f"target {targets[base]:+.2%}")


def cycle(st):
    now = datetime.now(timezone.utc)
    code, account = http("GET", f"{API}/v1/account", auth=True)
    if code != 200:
        log(f"account http={code} {str(account)[:200]}")
        return
    equity = float(account["equity"])
    pos = position_map()
    if pos is None:
        return
    # reconcile open orders (bind resting order excluded by the venue)
    ocode, orders = http("GET", f"{API}/v1/orders", auth=True)
    open_count = None
    if ocode == 200 and isinstance(orders, dict):
        items = orders.get("items", [])
        open_count = sum(
            1 for o in items if str(o.get("status", "")).lower() in ("accepted", "open", "pending", "new")
        )

    if "start_equity" not in st:
        st["start_equity"] = equity
        st["seq"] = st.get("seq", 0)
        st["scale"] = 1.0
        log(f"start equity {equity:.2f}")
    start = st["start_equity"]
    total = equity / start - 1.0

    day = now.strftime("%Y-%m-%d")
    if st.get("day") != day:
        st["day"] = day
        st["day_start"] = equity
        st["day_peak"] = equity
        st["day_locked"] = False
    st["day_peak"] = max(st.get("day_peak", equity), equity)
    day_ret = equity / st["day_start"] - 1.0
    day_peak_ret = st["day_peak"] / st["day_start"] - 1.0

    held = {s: round(q, 8) for s, q in pos.items() if q}
    log(
        f"cycle equity={equity:.2f} total={total:+.3%} day={day_ret:+.3%} "
        f"scale={st.get('scale', 1.0)} locked={st.get('day_locked')} "
        f"pos={held} open_orders={open_count} seq={st.get('seq', 0)}"
    )

    # terminal schedule
    if now >= FLATTEN_FROM:
        if held:
            flatten(st, pos, "final flatten")
        save_state(st)
        return
    if st.get("stopped"):
        if held:
            flatten(st, pos, "stopped")
        save_state(st)
        return

    # profit / loss guards
    if total >= 0.04:
        log("guard total +4%: flatten and stop")
        flatten(st, pos, "total +4%")
        st["stopped"] = True
        save_state(st)
        return
    if total >= 0.02 and st.get("scale", 1.0) > 0.5:
        st["scale"] = 0.5
        log("guard total +2%: cap halved")
    if total <= -0.015 and now.timestamp() >= st.get("pause_until", 0):
        log("guard total -1.5%: flatten, pause 24h, cap halved after")
        flatten(st, pos, "total -1.5%")
        st["pause_until"] = now.timestamp() + 24 * 3600
        st["scale"] = 0.5
        st["last_eval"] = 0
        save_state(st)
        return
    if not st.get("day_locked"):
        if day_ret >= 0.007:
            log("daily profit lock +0.70%: flatten and lock today")
            flatten(st, pos, "daily +0.70%")
            st["day_locked"] = True
            save_state(st)
            return
        if day_peak_ret >= 0.0035 and day_peak_ret - day_ret >= 0.002:
            log("daily giveback lock: flatten and lock today")
            flatten(st, pos, "daily giveback")
            st["day_locked"] = True
            save_state(st)
            return

    paused = now.timestamp() < st.get("pause_until", 0)
    if st.get("day_locked") or paused or now >= STOP_ENTRY:
        if held and (st.get("day_locked") or paused):
            flatten(st, pos, "locked/paused")
        save_state(st)
        return

    # 12h signal evaluation
    if now.timestamp() - st.get("last_eval", 0) >= EVAL_EVERY or st.get("force_eval"):
        fetched_at = time.time()
        signal = fetch_signal()
        if signal is None or time.time() - fetched_at > 120:
            log("signal skipped: feed missing or stale >120s, no entry")
            save_state(st)
            return
        targets = targets_from_signal(signal, st.get("scale", 1.0))
        log(
            "signal "
            + " ".join(
                f"{b} px={signal[b][0]:.2f} dev={signal[b][1]:+.3%} tgt={targets[b]:+.2%}"
                for b in SYMBOLS
            )
        )
        rebalance(st, signal, targets, equity, pos)
        st["last_eval"] = now.timestamp()
        st["force_eval"] = False
    save_state(st)


def main():
    global KEY
    if len(COMMIT8) != 8:
        log("RACE_COMMIT8 must be the 8-char submitted commit prefix")
        sys.exit(2)
    KEY = api_key()
    st = load_state()
    log(f"bot start commit8={COMMIT8} seq={st.get('seq', 0)}")
    while datetime.now(timezone.utc) < DEADLINE + timedelta(minutes=10):
        try:
            cycle(st)
        except Exception as exc:  # keep the week-long bot alive
            log(f"cycle error {type(exc).__name__}: {exc}")
        time.sleep(POLL)
    log("deadline passed, bot exits")


if __name__ == "__main__":
    main()
