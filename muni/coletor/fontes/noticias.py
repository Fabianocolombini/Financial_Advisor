from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote_plus

import feedparser

from coletor.httputil import get_text

SKIP_TERMS = [
    "options chain",
    "interactive stock chart",
    "stock chart",
    "distribution",
    "dividend announcement",
    "haiti",
    "haitilibre",
    "christmas fair",
    "feira de natal",
    "holiday market",
    "holiday markets",
    "craft fair",
    "craft fairs",
    "christmas market",
    "black friday",
    "recipe",
    "horoscope",
    "sports betting",
    "crypto",
    "nfl ",
    "nba ",
    "celebrity",
    "gift may be",
    "bay area holiday",
]

MUNI_KEEP = [
    "muni",
    "municipal",
    "bond",
    "treasury",
    "fed ",
    "federal reserve",
    "yield",
    "fidelity",
    "tax-exempt",
    "tax exempt",
    "issuer",
    "rating",
    "moodys",
    "s&p",
    "fitch",
]


def _google_rss(query: str) -> str:
    return (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=en-US&gl=US&ceid=US:en"
    )


def _issuer_tokens(emissor: str) -> list[str]:
    stop = {
        "the",
        "of",
        "and",
        "auth",
        "authority",
        "st",
        "state",
        "rev",
        "revenue",
        "grp",
        "group",
        "oblig",
        "ser",
        "series",
        "inc",
        "llc",
        "a",
        "an",
    }
    tokens = re.findall(r"[a-z0-9']{3,}", (emissor or "").lower())
    return [t for t in tokens if t not in stop][:6]


def _is_noise(title: str, link: str) -> bool:
    low = f"{title} {link}".lower()
    return any(s in low for s in SKIP_TERMS)


def _matches_issuer(title: str, emissor: str) -> bool:
    low = title.lower()
    toks = _issuer_tokens(emissor)
    if not toks:
        return False
    hits = sum(1 for t in toks if t in low)
    # exige pelo menos um token forte; dois se o nome for longo
    return hits >= (2 if len(toks) >= 3 else 1)


def _is_muni_relevant(title: str, link: str) -> bool:
    low = f"{title} {link}".lower()
    return any(k in low for k in MUNI_KEEP)


def fetch_noticias(
    data_coleta: str,
    emissores: list[str],
    extra_queries: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Busca notícias: genéricas do mercado muni + uma query por emissor da watchlist.

    Só marca `emissor_watchlist` quando o título casa com o emissor.
    Filtra ruído (Haiti, feiras de Natal, etc.).
    """
    emissores = [e.strip() for e in emissores if e and str(e).strip()]
    market_queries = list(extra_queries or [])
    market_queries += ["municipal bonds", "muni market", "municipal bond yields"]

    seen: set[str] = set()
    rows: list[dict[str, Any]] = []

    def ingest(q: str, *, issuer: str | None, limit: int) -> None:
        url = _google_rss(q)
        try:
            xml = get_text(url)
        except Exception:
            if q in {"municipal bonds", "muni market"}:
                try:
                    xml = get_text("https://www.bondbuyer.com/feed?rss=true")
                except Exception:
                    return
            else:
                return
        feed = feedparser.parse(xml)
        kept = 0
        for entry in feed.entries[:12]:
            if kept >= limit:
                break
            link = getattr(entry, "link", "") or ""
            title = getattr(entry, "title", "") or ""
            if not link or link in seen:
                continue
            if _is_noise(title, link):
                continue
            emissor_hit = ""
            if issuer:
                if not _matches_issuer(title, issuer):
                    continue
                emissor_hit = issuer
            else:
                if not _is_muni_relevant(title, link):
                    continue
                # tenta ligar a um emissor mesmo em query genérica
                for e in emissores:
                    if _matches_issuer(title, e):
                        emissor_hit = e
                        break
            seen.add(link)
            source = ""
            if getattr(entry, "source", None):
                source = getattr(entry.source, "title", "") or ""
            rows.append(
                {
                    "data_coleta": data_coleta,
                    "publicado_em": getattr(entry, "published", "") or getattr(entry, "updated", ""),
                    "titulo": title,
                    "fonte_noticia": source or "rss",
                    "url_final": link,
                    "termo_busca": q,
                    "emissor_watchlist": emissor_hit,
                }
            )
            kept += 1

    for q in market_queries:
        ingest(q, issuer=None, limit=4)

    for e in emissores:
        # query mais específica: emissor + municipal/bond
        ingest(f'"{e}" municipal OR bond OR muni', issuer=e, limit=3)
        ingest(e, issuer=e, limit=2)

    return rows
