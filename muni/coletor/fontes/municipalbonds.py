from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from coletor.dates import parse_maturity_token, parse_trade_datetime
from coletor.httputil import HttpError, get_text, load_fixture

BASE = "https://www.municipalbonds.com"
RECENT_URL = f"{BASE}/bonds/recent/"
ACTIVE_URL = f"{BASE}/bonds/most_active/"

SITE_NAME_RE = re.compile(r"municipalbonds?\.com", re.I)


def _num(raw: str) -> float | None:
    cleaned = re.sub(r"[%$+,\s]", "", raw or "")
    if cleaned in {"", "-", "—"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _volume(raw: str) -> float | None:
    cleaned = (raw or "").replace(",", "").replace("$", "").replace("+", "").strip()
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def map_tipo(raw: str) -> str:
    t = (raw or "").strip().lower()
    if "bought" in t:
        return "CLIENTE_COMPROU"
    if "sold" in t:
        return "CLIENTE_VENDEU"
    if "inter" in t:
        return "INTERDEALER"
    return ""


def lote_from_volume(volume: float | None) -> str:
    if volume is None:
        return ""
    return "VAREJO" if volume <= 100_000 else "INSTITUCIONAL"


def _content_title(soup: BeautifulSoup, cusip: str) -> str:
    """Nome do título no cabeçalho do conteúdo (não o <title>/<h1> do site)."""
    cusip_u = cusip.upper()
    for tag in soup.find_all(["h2", "h3"]):
        text = tag.get_text(" ", strip=True)
        if not text or SITE_NAME_RE.search(text):
            continue
        if cusip_u in text.upper() or len(text) > 20:
            cleaned = re.sub(rf"\s*-\s*{re.escape(cusip_u)}\s*$", "", text, flags=re.I).strip()
            cleaned = SITE_NAME_RE.sub("", cleaned).strip(" -|")
            if cleaned and not SITE_NAME_RE.search(cleaned):
                return cleaned
    # fallback: <title> sem o sufixo do site
    if soup.title:
        t = soup.title.get_text(" ", strip=True)
        t = re.sub(r"\s*-\s*MunicipalBonds\.com\s*$", "", t, flags=re.I).strip()
        if t.upper().startswith(cusip_u):
            parts = t.split(" - ", 1)
            t = parts[1].strip() if len(parts) > 1 else t
        if t and not SITE_NAME_RE.search(t):
            return t
    return ""


def parse_recent_html(
    html: str,
    data_coleta: str,
    agora: datetime | None = None,
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    rows: list[dict[str, Any]] = []
    for tr in soup.select("tr.row, tr.alt_row"):
        link = tr.select_one('a[href*="/bonds/issue/"]')
        if not link:
            continue
        m = re.search(r"/bonds/issue/([0-9A-Za-z]{9})", link.get("href", ""))
        if not m:
            continue
        cusip = m.group(1).upper()
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 6:
            continue
        dt_iso, inferred = parse_trade_datetime("", cells[0], agora=agora)
        preco = _num(cells[4])
        yld = _num(cells[5])
        vol = _volume(cells[6] if len(cells) > 6 else "")
        tipo = map_tipo(cells[7] if len(cells) > 7 else "")
        venc_iso, venc_inf = parse_maturity_token(cells[2])
        cupom = _num(cells[3])
        rows.append(
            {
                "data_coleta": data_coleta,
                "data_hora_negocio": dt_iso,
                "data_inferida": "True" if inferred else "False",
                "cusip": cusip,
                "preco": preco,
                "yield_pct": yld,
                "volume_face_usd": vol,
                "tipo_negocio": tipo,
                "lote": lote_from_volume(vol),
                "origem_pagina": "recent",
                "url": urljoin(BASE, f"/bonds/issue/{cusip}"),
                "descricao": cells[1],
                "vencimento_raw": cells[2],
                "vencimento": venc_iso,
                "vencimento_dia_inferido": "True" if venc_inf else "False",
                "cupom_raw": cells[3],
                "cupom_pct": cupom,
            }
        )
    if not rows:
        raise ValueError("seletor não encontrado: tr.row/tr.alt_row na página recent")
    return rows


def parse_most_active_html(html: str, data_coleta: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    rows: list[dict[str, Any]] = []
    for tr in soup.select("tr.row, tr.alt_row"):
        link = tr.select_one('a[href*="/bonds/issue/"]')
        if not link:
            continue
        m = re.search(r"/bonds/issue/([0-9A-Za-z]{9})", link.get("href", ""))
        if not m:
            continue
        cusip = m.group(1).upper()
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 5:
            continue
        venc_iso, venc_inf = parse_maturity_token(cells[2])
        rows.append(
            {
                "data_coleta": data_coleta,
                "as_of": data_coleta,
                "cusip": cusip,
                "descricao": cells[0],
                "n_negocios": _num(cells[1]),
                "vencimento_raw": cells[2],
                "vencimento": venc_iso,
                "vencimento_dia_inferido": "True" if venc_inf else "False",
                "yield_pct": _num(cells[3]),
                "preco": _num(cells[4]),
                "volume_face_usd": _volume(cells[5] if len(cells) > 5 else ""),
                "url": urljoin(BASE, f"/bonds/issue/{cusip}"),
                "origem_pagina": "most_active",
            }
        )
    if not rows:
        raise ValueError("seletor não encontrado: tr.row/tr.alt_row na página most_active")
    return rows


def parse_issue_html(
    html: str,
    cusip: str,
    data_coleta: str,
    agora: datetime | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text("\n", strip=True)
    title = _content_title(soup, cusip)
    if SITE_NAME_RE.fullmatch(title.strip()) or not title:
        title = ""
    attrs: dict[str, Any] = {
        "cusip": cusip.upper(),
        "emissor": title.split(" - ")[0][:100] if title else "",
        "descricao": title,
        "estado": "",
        "setor": "",
        "estrutura": "",
        "cupom_pct": None,
        "vencimento": "",
        "vencimento_dia_inferido": "",
        "data_call": "",
        "preco_call": None,
        "rating_moodys": "",
        "rating_sp": "",
        "rating_fitch": "",
        "rating_apenas_seguro": "",
        "amt": "",
        "tributavel": "",
        "emissao_nova": "",
        "data_emissao": "",
        "fonte_atributos": "municipalbonds_issue",
        "atualizado_em": data_coleta,
        "url": urljoin(BASE, f"/bonds/issue/{cusip.upper()}"),
    }

    for td in soup.find_all("td"):
        t = td.get_text(" ", strip=True)
        if t.lower().startswith("coupon:"):
            attrs["cupom_pct"] = _num(t.split(":", 1)[1])
        if t.lower().startswith("maturity date:"):
            raw = t.split(":", 1)[1].strip()
            iso, inferred = parse_maturity_token(raw)
            attrs["vencimento"] = iso
            attrs["vencimento_dia_inferido"] = "True" if inferred else "False"

    desc = (attrs["descricao"] or "") + " " + text[:800]
    if re.search(r"\bamt\b", desc, re.I):
        attrs["amt"] = "S"
    if re.search(r"taxable", desc, re.I):
        attrs["tributavel"] = "S"

    trades: list[dict[str, Any]] = []
    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True).lower() for th in table.find_all("th")]
        if not headers or "trade date" not in " ".join(headers):
            continue
        for tr in table.find_all("tr")[1:]:
            cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cells) < 7:
                continue
            dt_iso, inferred = parse_trade_datetime(cells[0], cells[1], agora=agora)
            vol = _volume(cells[6])
            tipo = map_tipo(cells[7] if len(cells) > 7 else "")
            trades.append(
                {
                    "data_coleta": data_coleta,
                    "data_hora_negocio": dt_iso,
                    "data_inferida": "True" if inferred else "False",
                    "cusip": cusip.upper(),
                    "preco": _num(cells[4]),
                    "yield_pct": _num(cells[5]),
                    "volume_face_usd": vol,
                    "tipo_negocio": tipo,
                    "lote": lote_from_volume(vol),
                    "origem_pagina": "issue",
                    "url": attrs["url"],
                }
            )
        break

    return attrs, trades


def fetch_recent(
    data_coleta: str,
    fixture: str | None = None,
    agora: datetime | None = None,
) -> list[dict[str, Any]]:
    try:
        html = load_fixture(fixture) if fixture else get_text(RECENT_URL)
    except Exception as e:
        raise HttpError(f"recent: {e}") from e
    return parse_recent_html(html, data_coleta, agora=agora)


def fetch_most_active(data_coleta: str, fixture: str | None = None) -> list[dict[str, Any]]:
    try:
        html = load_fixture(fixture) if fixture else get_text(ACTIVE_URL)
    except Exception as e:
        raise HttpError(f"most_active: {e}") from e
    return parse_most_active_html(html, data_coleta)


def fetch_issue(
    cusip: str,
    data_coleta: str,
    fixture: str | None = None,
    agora: datetime | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        if fixture:
            html = load_fixture(fixture)
        else:
            html = get_text(f"{BASE}/bonds/issue/{cusip}")
    except Exception as e:
        raise HttpError(f"issue/{cusip}: {e}") from e
    return parse_issue_html(html, cusip, data_coleta, agora=agora)
