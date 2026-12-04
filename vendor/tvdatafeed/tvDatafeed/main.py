"""Minimal TradingView historical-bar client (no login).

Vendored replacement for the tvdatafeed package (github.com/rongardF/tvdatafeed, MIT, derived from
StreamAlpha/tvdatafeed by Anoop Jangra), whose GitHub repository disappeared on 4 Dec 2026.
Keeps the same public API the BMR-Com desks use: TvDatafeed(), Interval, TvDatafeed.get_hist().
Only the anonymous (nologin) websocket path is implemented.
"""
import datetime
import enum
import json
import logging
import random
import re
import string

import pandas as pd
from websocket import create_connection

logger = logging.getLogger(__name__)

WS_URL = "wss://data.tradingview.com/socket.io/websocket"
ORIGIN = "https://data.tradingview.com"


class Interval(enum.Enum):
    in_1_minute = "1"
    in_3_minute = "3"
    in_5_minute = "5"
    in_15_minute = "15"
    in_30_minute = "30"
    in_45_minute = "45"
    in_1_hour = "1H"
    in_2_hour = "2H"
    in_3_hour = "3H"
    in_4_hour = "4H"
    in_daily = "1D"
    in_weekly = "1W"
    in_monthly = "1M"


def _rand(prefix):
    return prefix + "".join(random.choice(string.ascii_lowercase) for _ in range(12))


def _frame(obj):
    s = obj if isinstance(obj, str) else json.dumps(obj, separators=(",", ":"))
    return "~m~%d~m~%s" % (len(s), s)


_SPLIT = re.compile(r"~m~(\d+)~m~")


def _messages(raw):
    """Split a websocket frame into its payloads (JSON dicts or heartbeat strings)."""
    out, pos = [], 0
    while True:
        m = _SPLIT.search(raw, pos)
        if not m:
            break
        n, start = int(m.group(1)), m.end()
        payload = raw[start:start + n]
        pos = start + n
        if payload.startswith("~h~"):
            out.append(payload)
            continue
        try:
            out.append(json.loads(payload))
        except ValueError:
            pass
    return out


class TvDatafeed:
    def __init__(self, username=None, password=None, timeout=20, **_ignored):
        if username or password:
            logger.warning("vendored tvDatafeed supports only the no-login mode; credentials ignored")
        self.token = "unauthorized_user_token"
        self.timeout = timeout
        self.ws = None

    def _send(self, method, params):
        self.ws.send(_frame({"m": method, "p": params}))

    @staticmethod
    def _format_symbol(symbol, exchange, contract=None):
        if ":" in symbol:
            return symbol
        if contract is None:
            return f"{exchange}:{symbol}"
        if isinstance(contract, int):
            return f"{exchange}:{symbol}{contract}!"
        raise ValueError("not a valid contract")

    def get_hist(self, symbol, exchange="NSE", interval=Interval.in_daily, n_bars=10,
                 fut_contract=None, extended_session=False):
        symbol = self._format_symbol(symbol, exchange, fut_contract)
        iv = interval.value if isinstance(interval, Interval) else str(interval)
        chart, quote = _rand("cs_"), _rand("qs_")
        bars, done = {}, False
        try:
            self.ws = create_connection(WS_URL, header=["Origin: " + ORIGIN], timeout=self.timeout)
            self._send("set_auth_token", [self.token])
            self._send("chart_create_session", [chart, ""])
            self._send("quote_create_session", [quote])
            self._send("quote_add_symbols", [quote, symbol])
            sess = '"extended"' if extended_session else '"regular"'
            self._send("resolve_symbol", [chart, "symbol_1",
                       '={"symbol":"' + symbol + '","adjustment":"splits","session":' + sess + "}"])
            self._send("create_series", [chart, "s1", "s1", "symbol_1", iv, int(n_bars)])
            while not done:
                raw = self.ws.recv()
                for msg in _messages(raw):
                    if isinstance(msg, str):          # heartbeat: echo it back
                        self.ws.send(_frame(msg))
                        continue
                    m = msg.get("m")
                    if m in ("timescale_update", "du"):
                        p = msg.get("p", [])
                        if len(p) > 1 and isinstance(p[1], dict):
                            for row in (p[1].get("s1") or {}).get("s", []) or []:
                                v = row.get("v") or []
                                if len(v) >= 5:
                                    bars[v[0]] = v
                    elif m == "series_completed":
                        done = True
                    elif m in ("symbol_error", "critical_error", "series_error"):
                        logger.error("tradingview %s for %s: %s", m, symbol, msg.get("p"))
                        done = True
        except Exception as e:  # network errors: return what we have (callers handle None)
            logger.error("tvDatafeed error for %s: %s", symbol, e)
        finally:
            try:
                if self.ws is not None:
                    self.ws.close()
            except Exception:
                pass
            self.ws = None
        if not bars:
            logger.error("no data, please check the exchange and symbol (%s)", symbol)
            return None
        rows = []
        for t in sorted(bars):
            v = bars[t]
            rows.append([datetime.datetime.fromtimestamp(float(v[0])), float(v[1]), float(v[2]),
                         float(v[3]), float(v[4]), float(v[5]) if len(v) > 5 and v[5] is not None else 0.0])
        df = pd.DataFrame(rows, columns=["datetime", "open", "high", "low", "close", "volume"]).set_index("datetime")
        df.insert(0, "symbol", value=symbol)
        return df
