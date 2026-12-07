from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from coletor.dates import NY, iso_date
from coletor.httputil import get_text, load_fixture

TREASURY_URL = "https://home.treasury.gov/sites/default/files/interest-rates/yield.xml"

SERIES = {
    "BC_1MONTH": "UST_1m",
    "BC_3MONTH": "UST_3m",
    "BC_6MONTH": "UST_6m",
    "BC_1YEAR": "UST_1a",
    "BC_2YEAR": "UST_2a",
    "BC_5YEAR": "UST_5a",
    "BC_10YEAR": "UST_10a",
    "BC_20YEAR": "UST_20a",
    "BC_30YEAR": "UST_30a",
}


def _tag(block: str, name: str) -> str | None:
    m = re.search(rf"<{name}>(.*?)</{name}>", block)
    return m.group(1).strip() if m else None


def parse_treasury_xml(xml: str, data_coleta: str) -> list[dict[str, Any]]:
    blocks = re.findall(r"<G_NEW_DATE>[\s\S]*?</G_NEW_DATE>", xml)
    if not blocks:
        raise ValueError("Treasury XML sem G_NEW_DATE")
    last = blocks[-1]
    new_date = _tag(last, "NEW_DATE") or ""
    # MM-DD-YYYY
    m = re.match(r"^(\d{2})-(\d{2})-(\d{4})$", new_date)
    if not m:
        raise ValueError(f"NEW_DATE inválida: {new_date}")
    as_of = f"{m.group(3)}-{m.group(1)}-{m.group(2)}"
    rows: list[dict[str, Any]] = []
    for xml_tag, serie in SERIES.items():
        raw = _tag(last, xml_tag)
        if raw is None or raw == "":
            continue
        rows.append(
            {
                "data_coleta": data_coleta,
                "as_of": as_of,
                "serie": serie,
                "valor": float(raw),
                "unidade": "pct",
                "fonte": "treasury_yield_xml",
            }
        )
    return rows


def fetch_treasury(data_coleta: str, fixture: str | None = None) -> list[dict[str, Any]]:
    xml = load_fixture(fixture) if fixture else get_text(TREASURY_URL)
    return parse_treasury_xml(xml, data_coleta)
