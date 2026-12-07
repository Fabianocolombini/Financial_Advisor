from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")

# Feriados US usados para inferir dia útil anterior (fixível; ampliar conforme necessário)
US_HOLIDAYS = {
    date(2025, 1, 1),
    date(2025, 1, 20),
    date(2025, 2, 17),
    date(2025, 5, 26),
    date(2025, 6, 19),
    date(2025, 7, 4),
    date(2025, 9, 1),
    date(2025, 11, 27),
    date(2025, 12, 25),
    date(2026, 1, 1),
    date(2026, 1, 19),
    date(2026, 2, 16),
    date(2026, 5, 25),
    date(2026, 6, 19),
    date(2026, 7, 3),  # observado
    date(2026, 9, 7),
    date(2026, 11, 26),
    date(2026, 12, 25),
}

_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


def now_ny() -> datetime:
    return datetime.now(tz=NY)


def today_ny() -> date:
    return now_ny().date()


def iso_date(d: date | datetime | str | None) -> str:
    if d is None or d == "":
        return ""
    if isinstance(d, datetime):
        return d.date().isoformat()
    if isinstance(d, date):
        return d.isoformat()
    return str(d)


def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in US_HOLIDAYS


def previous_business_day(d: date) -> date:
    cur = d - timedelta(days=1)
    while not is_business_day(cur):
        cur -= timedelta(days=1)
    return cur


def parse_maturity_token(raw: str) -> tuple[str, bool]:
    """Converte '2042 -May' / '2056-11-01' → (ISO date, dia_inferido)."""
    if not raw:
        return "", False
    text = re.sub(r"\s+", " ", raw.strip())
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", text)
    if m:
        return text, False
    m = re.match(r"^(\d{4})\s*-?\s*([A-Za-z]+)$", text)
    if m:
        year = int(m.group(1))
        month = _MONTHS.get(m.group(2).lower()[:3]) or _MONTHS.get(m.group(2).lower())
        if month:
            return f"{year:04d}-{month:02d}-01", True
    m = re.match(r"^(\d{4})$", text)
    if m:
        return f"{m.group(1)}-01-01", True
    return "", False


def parse_clock(trade_time: str) -> tuple[int, int] | None:
    t = (trade_time or "").strip().lower().replace(" ", "")
    m = re.match(r"^(\d{1,2}):(\d{2})(am|pm)?$", t)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2))
    ampm = m.group(3)
    if ampm == "pm" and hour != 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    return hour, minute


def infer_trade_day_for_time_only(
    trade_time: str,
    agora: datetime | None = None,
) -> tuple[date, bool]:
    """
    Quando a página só mostra a hora, atribui o dia útil mais recente
    em que esse horário já passou (America/New_York).
    Ex.: segunda 09:56 + 10:30pm → sexta anterior.
    """
    agora = agora or now_ny()
    clock = parse_clock(trade_time)
    if clock is None:
        d = agora.date()
        if not is_business_day(d):
            d = previous_business_day(d)
        return d, True

    hour, minute = clock
    candidate = datetime(agora.year, agora.month, agora.day, hour, minute, tzinfo=NY)
    if candidate <= agora and is_business_day(candidate.date()):
        return candidate.date(), True

    # horário ainda não ocorreu hoje (ou hoje não é dia útil) → dia útil anterior
    d = previous_business_day(agora.date())
    return d, True


def parse_trade_datetime(
    trade_date: str,
    trade_time: str,
    coleta: date | None = None,
    agora: datetime | None = None,
) -> tuple[str, bool]:
    """Retorna (iso datetime NY, data_inferida)."""
    agora = agora or now_ny()
    inferred = False
    d: date | None = None

    if trade_date:
        try:
            d = date.fromisoformat(trade_date[:10])
        except ValueError:
            d = None

    if d is None:
        d, inferred = infer_trade_day_for_time_only(trade_time, agora=agora)
    else:
        inferred = False

    clock = parse_clock(trade_time)
    if clock is None:
        hour, minute = 0, 0
        inferred = True
    else:
        hour, minute = clock

    dt = datetime(d.year, d.month, d.day, hour, minute, tzinfo=NY)
    # nunca gravar no futuro
    if dt > agora:
        d = previous_business_day(d)
        dt = datetime(d.year, d.month, d.day, hour, minute, tzinfo=NY)
        inferred = True

    return dt.isoformat(), inferred


def business_days_back(end: date, n: int) -> date:
    d = end
    seen = 0
    while seen < n:
        d -= timedelta(days=1)
        if is_business_day(d):
            seen += 1
    return d


def meses_cupom_from_vencimento(vencimento_iso: str) -> str:
    if not vencimento_iso or len(vencimento_iso) < 7:
        return ""
    month = int(vencimento_iso[5:7])
    labels = {
        1: "jan",
        2: "fev",
        3: "mar",
        4: "abr",
        5: "mai",
        6: "jun",
        7: "jul",
        8: "ago",
        9: "set",
        10: "out",
        11: "nov",
        12: "dez",
    }
    pair = sorted([month, ((month + 5) % 12) + 1])
    return f"{labels[pair[0]]}|{labels[pair[1]]}"
