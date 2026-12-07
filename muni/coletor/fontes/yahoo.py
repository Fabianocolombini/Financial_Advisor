from __future__ import annotations

from typing import Any

import requests

from coletor.httputil import USER_AGENT, _throttle

ETF_TICKERS = ["MUB", "VTEB", "HYD", "HYMB", "SHM", "SUB", "IBMU", "TLT"]


def fetch_etfs(data_coleta: str, tickers: list[str] | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol in tickers or ETF_TICKERS:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=5d"
        _throttle(url)
        resp = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=30,
        )
        resp.raise_for_status()
        payload = resp.json()
        result = (payload.get("chart") or {}).get("result") or []
        if not result:
            continue
        meta = result[0].get("meta") or {}
        closes = [
            c
            for c in ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close")
            or []
            if isinstance(c, (int, float))
        ]
        if not closes:
            continue
        last = float(closes[-1])
        prev = float(closes[-2]) if len(closes) > 1 else last
        var1d = ((last - prev) / prev) * 100 if prev else None
        price = float(meta.get("regularMarketPrice") or last)
        rows.append(
            {
                "data_coleta": data_coleta,
                "as_of": data_coleta,
                "serie": f"ETF_{symbol}_PRECO",
                "valor": price,
                "unidade": "usd",
                "fonte": "yahoo_finance",
            }
        )
        if var1d is not None:
            rows.append(
                {
                    "data_coleta": data_coleta,
                    "as_of": data_coleta,
                    "serie": f"ETF_{symbol}_VAR1D_PCT",
                    "valor": round(var1d, 3),
                    "unidade": "pct",
                    "fonte": "yahoo_finance",
                }
            )
    return rows
