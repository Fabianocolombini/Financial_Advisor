from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from coletor.dates import parse_maturity_token
from coletor.filtros import normalizar_setor


def load_setores(path: str | Path = "config/setores.yaml") -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_estados(path: str | Path = "config/estados.yaml") -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


KNOWN_SETORES = {
    "hospital",
    "habitacao",
    "habitacao_sf",
    "aeroporto",
    "ensino_superior_privado",
    "ensino_superior_publico",
    "go_estado",
    "go_local",
    "go_escolar",
    "agua_esgoto",
    "energia",
    "transporte",
    "imposto_dedicado",
    "mud",
    "taxa_hoteleira",
    "etf_muni",
    "money_market",
    "outros",
    "a_classificar",
}


def classificar_setor(descricao: str, cfg: dict[str, Any] | None = None) -> str:
    cfg = cfg or load_setores()
    raw = (descricao or "").strip().lower()
    if raw in KNOWN_SETORES or raw.startswith("habitacao"):
        return normalizar_setor(raw)
    text = raw
    for item in cfg.get("mapeamentos", []):
        for palavra in item.get("palavras", []):
            if palavra.lower() in text:
                return (
                    normalizar_setor(item["setor"])
                    if str(item["setor"]).startswith("habitacao")
                    else item["setor"]
                )
    return cfg.get("default", "outros")


def detectar_estrutura(descricao: str, cfg: dict[str, Any] | None = None) -> str:
    cfg = cfg or load_setores()
    text = (descricao or "").lower()
    for palavra in (cfg.get("estrutura_cop") or {}).get("palavras", []):
        if palavra.lower() in text:
            return "COP"
    return ""


def extrair_estado(descricao: str, cfg: dict[str, Any] | None = None) -> str:
    """Infere UF a partir da descrição.

    Remove tokens `series X` / `ser X` antes do match — senão "SERIES C"
    casa com o padrão antigo de South Carolina (`s c`).
    """
    import re

    cfg = cfg or load_estados()
    raw = (descricao or "").lower()
    raw = re.sub(r"\bseries?\s+[a-z0-9-]+\b", " ", raw)
    text = f" {raw} "
    for item in cfg.get("abreviacoes", []):
        for padrao in item.get("padroes", []):
            p = padrao.lower()
            if p in text:
                return item["estado"]
    return ""


def load_enriquecimento(path: str | Path = "data/enriquecimento_manual.csv") -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        return pd.DataFrame(
            columns=[
                "cusip",
                "rating_moodys",
                "rating_sp",
                "rating_fitch",
                "rating_apenas_seguro",
                "data_call",
                "preco_call",
                "amt",
                "setor",
                "fonte",
                "data",
            ]
        )
    df = pd.read_csv(p, dtype=str).fillna("")
    if df.empty:
        return df
    df = df.sort_values("data")
    return df.groupby("cusip", as_index=False).tail(1)


def merge_enriquecimento(universo: pd.DataFrame, enriq: pd.DataFrame) -> pd.DataFrame:
    if enriq.empty:
        return universo
    out = universo.copy()
    enriq = enriq.set_index("cusip")
    for cusip, row in enriq.iterrows():
        mask = out["cusip"].astype(str).str.upper() == str(cusip).upper()
        if not mask.any():
            continue
        for col in [
            "rating_moodys",
            "rating_sp",
            "rating_fitch",
            "rating_apenas_seguro",
            "data_call",
            "preco_call",
            "amt",
            "setor",
        ]:
            val = row.get(col, "")
            if val != "" and val is not None:
                out.loc[mask, col] = val
        fontes = out.loc[mask, "fonte_atributos"].astype(str)
        out.loc[mask, "fonte_atributos"] = fontes + "|enriquecimento_manual"
    return out


def apply_watchlist_overrides(universo: pd.DataFrame, watchlist: pd.DataFrame) -> pd.DataFrame:
    """Estado/setor/rating/call da watchlist ganham da página do título (evita SC por SERIES C)."""
    if universo.empty or watchlist.empty:
        return universo
    out = universo.copy()
    wl = watchlist[watchlist["id_tipo"].astype(str) == "CUSIP"].copy()
    for _, w in wl.iterrows():
        cusip = str(w["id"]).upper()
        mask = out["cusip"].astype(str).str.upper() == cusip
        if not mask.any():
            continue
        for col_u, col_w in [
            ("estado", "estado"),
            ("setor", "setor"),
            ("emissor", "emissor"),
            ("descricao", "descricao"),
            ("cupom_pct", "cupom_pct"),
            ("vencimento", "vencimento"),
            ("data_call", "data_call"),
            ("preco_call", "preco_call"),
            ("rating_moodys", "rating_moodys"),
            ("rating_sp", "rating_sp"),
            ("rating_fitch", "rating_fitch"),
            ("rating_apenas_seguro", "rating_apenas_seguro"),
            ("amt", "amt"),
        ]:
            val = w.get(col_w, "")
            if val is not None and str(val).strip() != "":
                out.loc[mask, col_u] = val
        fontes = out.loc[mask, "fonte_atributos"].astype(str)
        out.loc[mask, "fonte_atributos"] = fontes.map(
            lambda s: s if "watchlist_override" in s else (s + "|watchlist_override" if s else "watchlist_override")
        )
    return out


UNIVERSO_COLS = [
    "cusip",
    "emissor",
    "descricao",
    "estado",
    "setor",
    "estrutura",
    "cupom_pct",
    "vencimento",
    "vencimento_dia_inferido",
    "data_call",
    "preco_call",
    "rating_moodys",
    "rating_sp",
    "rating_fitch",
    "rating_apenas_seguro",
    "amt",
    "tributavel",
    "emissao_nova",
    "data_emissao",
    "fonte_atributos",
    "atualizado_em",
]


_COALESCE_COLS = [
    "emissor",
    "descricao",
    "estado",
    "setor",
    "estrutura",
    "cupom_pct",
    "vencimento",
    "vencimento_dia_inferido",
    "data_call",
    "preco_call",
    "rating_moodys",
    "rating_sp",
    "rating_fitch",
    "rating_apenas_seguro",
    "amt",
    "tributavel",
    "emissao_nova",
    "data_emissao",
    "url",
]


def _coalesce_group(g: pd.DataFrame) -> pd.Series:
    """Mantém a linha mais completa, preenchendo rating/call/estado vazios de outras fontes."""
    g = g.copy()
    g["_has_attrs"] = (
        g["cupom_pct"].astype(str).str.len().gt(0) & g["vencimento"].astype(str).str.len().gt(0)
    ).astype(int)
    g = g.sort_values(["_has_attrs", "atualizado_em"])
    best = g.iloc[-1].copy()
    for col in _COALESCE_COLS:
        if col not in g.columns:
            continue
        if str(best.get(col) or "").strip():
            continue
        for val in g[col].tolist():
            if str(val or "").strip():
                best[col] = val
                break
    fontes = [str(x) for x in g.get("fonte_atributos", pd.Series(dtype=str)).tolist() if str(x).strip()]
    if fontes:
        # dedupe preservando ordem
        seen: set[str] = set()
        ordered: list[str] = []
        for f in fontes:
            for part in str(f).split("|"):
                if part and part not in seen:
                    seen.add(part)
                    ordered.append(part)
        best["fonte_atributos"] = "|".join(ordered)
    return best


def upsert_universo(existing: pd.DataFrame, novos: list[dict[str, Any]]) -> pd.DataFrame:
    add = pd.DataFrame(novos)
    if add.empty and existing.empty:
        return pd.DataFrame(columns=UNIVERSO_COLS)
    if existing.empty:
        base = add
    elif add.empty:
        base = existing
    else:
        base = pd.concat([existing, add], ignore_index=True)
    for c in UNIVERSO_COLS:
        if c not in base.columns:
            base[c] = ""
    rows: list[dict[str, Any]] = []
    for cusip, g in base.groupby("cusip", sort=False):
        row = _coalesce_group(g)
        row["cusip"] = cusip
        rows.append(row.to_dict())
    out = pd.DataFrame(rows)
    for c in UNIVERSO_COLS:
        if c not in out.columns:
            out[c] = ""
    return out[UNIVERSO_COLS]


def ensure_vencimento(row: dict[str, Any]) -> dict[str, Any]:
    if not row.get("vencimento") and row.get("vencimento_raw"):
        iso, inferred = parse_maturity_token(str(row["vencimento_raw"]))
        row["vencimento"] = iso
        row["vencimento_dia_inferido"] = "True" if inferred else "False"
    return row


def precisa_pagina_titulo(row: dict[str, Any] | pd.Series) -> bool:
    cupom = row.get("cupom_pct")
    venc = row.get("vencimento")
    return cupom in (None, "") or venc in (None, "")
