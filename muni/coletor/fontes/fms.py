from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from coletor.httputil import get_text, load_fixture

FMS_URL = "https://www.fmsbonds.com/market-yields/"

ORDER = [
    ("FMS_AAA_10", "FMS_AAA_20", "FMS_AAA_30"),
    ("FMS_AA_10", "FMS_AA_20", "FMS_AA_30"),
    ("FMS_A_10", "FMS_A_20", "FMS_A_30"),
]


def _parse_as_of(html: str) -> str:
    m = re.search(r"as of\s+(\d{1,2})/(\d{1,2})/(\d{4})", html, re.I)
    if not m:
        return ""
    return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"


def parse_fms_html(html: str, data_coleta: str) -> list[dict[str, Any]]:
    tds = [
        re.sub("<[^>]+>", "", m).strip()
        for m in re.findall(r"<td[^>]*>([\s\S]*?)</td>", html, re.I)
    ]
    useful = [t for t in tds if t]
    values: list[float] = []
    for i in range(len(useful) - 3):
        if useful[i].lower() != "national":
            continue
        if not re.match(r"^(10|20|30)\s*year$", useful[i + 1].lower()):
            continue
        try:
            values.append(float(useful[i + 2]))
        except ValueError:
            continue
        if len(values) >= 9:
            break

    as_of = _parse_as_of(html) or data_coleta
    rows: list[dict[str, Any]] = []
    flat = [s for group in ORDER for s in group]
    for serie, valor in zip(flat, values):
        rows.append(
            {
                "data_coleta": data_coleta,
                "as_of": as_of,
                "serie": serie,
                "valor": valor,
                "unidade": "pct",
                "fonte": "fmsbonds_market_yields",
            }
        )
    if len(rows) < 9:
        raise ValueError(f"FMS parse incompleto: {len(rows)} séries (esperado 9)")
    return rows


def fetch_fms(data_coleta: str, fixture: str | None = None) -> list[dict[str, Any]]:
    html = load_fixture(fixture) if fixture else get_text(FMS_URL)
    return parse_fms_html(html, data_coleta)
