from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

RATING_ORDEM_SP = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-"]
RATING_ORDEM_MOODYS = ["Aaa", "Aa1", "Aa2", "Aa3", "A1", "A2", "A3", "Baa1", "Baa2", "Baa3", "Ba1", "Ba2", "Ba3"]


def load_regras(path: str | Path = "config/regras.yaml") -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _idx(order: list[str], rating: str) -> int | None:
    if not rating:
        return None
    try:
        return order.index(rating)
    except ValueError:
        lower = {r.lower(): i for i, r in enumerate(order)}
        return lower.get(rating.lower())


def rating_abaixo_minimo(sp: str, moodys: str, min_sp: str, min_moodys: str) -> bool:
    checks = []
    if sp:
        i = _idx(RATING_ORDEM_SP, sp)
        m = _idx(RATING_ORDEM_SP, min_sp)
        if i is not None and m is not None:
            checks.append(i > m)
    if moodys:
        i = _idx(RATING_ORDEM_MOODYS, moodys)
        m = _idx(RATING_ORDEM_MOODYS, min_moodys)
        if i is not None and m is not None:
            checks.append(i > m)
    return any(checks)


def normalizar_setor(setor: str) -> str:
    s = (setor or "").strip().lower()
    if s.startswith("habitacao"):
        return "habitacao"
    return s


def avaliar(
    titulo: dict[str, Any],
    carteira: dict[str, Any],
    regras: dict[str, Any] | None = None,
) -> tuple[str, list[str], list[str]]:
    """Retorna (status_filtro, motivos_reprovacao, alertas)."""
    r = regras or load_regras()
    motivos: list[str] = []
    alertas: list[str] = []

    # Dados mínimos: sem vencimento/cupom → PENDENTE_DADOS (fora do ranking)
    pendencias_dados: list[str] = []
    if not titulo.get("vencimento"):
        pendencias_dados.append("VENCIMENTO_PENDENTE")
    cupom = titulo.get("cupom_pct")
    if cupom in (None, ""):
        pendencias_dados.append("CUPOM_PENDENTE")
    if not titulo.get("tem_preco_ref_valido"):
        pendencias_dados.append("PRECO_REF_PENDENTE")

    if pendencias_dados:
        return "PENDENTE_DADOS", pendencias_dados, alertas

    venc = titulo.get("vencimento") or ""
    if venc and (venc < r["vencimento_min"] or venc > r["vencimento_max"]):
        motivos.append("VENCIMENTO_FORA")

    ytw = titulo.get("ytw_ref_pct")
    if ytw is not None and ytw < float(r["ytw_min_pct"]):
        motivos.append("YTW_ABAIXO_PISO")

    preco = titulo.get("preco_ref")
    if preco is not None and preco < float(r["preco_min"]):
        motivos.append("PRECO_ABAIXO_95")

    if r.get("excluir_amt") and titulo.get("amt") == "S":
        motivos.append("AMT")
    if r.get("excluir_tributavel") and titulo.get("tributavel") == "S":
        motivos.append("TRIBUTAVEL")
    if r.get("excluir_rating_apenas_seguro") and titulo.get("rating_apenas_seguro") == "S":
        motivos.append("RATING_SO_SEGURO")

    if rating_abaixo_minimo(
        titulo.get("rating_sp") or "",
        titulo.get("rating_moodys") or "",
        r["rating_min_sp"],
        r["rating_min_moodys"],
    ):
        motivos.append("RATING_ABAIXO_A-")

    setor = normalizar_setor(titulo.get("setor") or "")
    if setor == "hospital":
        q = int(carteira.get("setor_counts", {}).get("hospital", 0))
        if q >= int(r["max_hospitais"]):
            motivos.append("LIMITE_HOSPITAIS")

    wl_status = (carteira.get("watchlist_status") or {}).get(titulo.get("cusip") or "")
    if wl_status in {"POSICAO", "DESCARTADO", "COMPRA_A_CONFIRMAR"}:
        motivos.append(f"JA_NA_WATCHLIST:{wl_status}")

    if not titulo.get("tem_negocio_recente"):
        motivos.append("SEM_NEGOCIO_RECENTE")

    # APROVADO_COM_PENDENCIA: só rating/call/AMT
    if not (titulo.get("rating_sp") or titulo.get("rating_moodys") or titulo.get("rating_fitch")):
        alertas.append("RATING_PENDENTE")
    if not titulo.get("data_call"):
        alertas.append("CALL_PENDENTE")
    if not titulo.get("amt"):
        alertas.append("AMT_PENDENTE")

    q_setor = int(carteira.get("setor_counts", {}).get(setor, 0)) if setor else 0
    if setor and q_setor >= int(r.get("alerta_setor_a_partir_de", 3)):
        alertas.append(f"CONCENTRACAO_SETOR:{setor}")

    if (preco or 0) > 102 and titulo.get("resgate_extraordinario") == "S":
        alertas.append("PREMIO_COM_RESGATE")

    if motivos:
        return "REPROVADO", motivos, alertas
    if any(a in {"RATING_PENDENTE", "CALL_PENDENTE", "AMT_PENDENTE"} for a in alertas):
        return "APROVADO_COM_PENDENCIA", motivos, alertas
    return "APROVADO", motivos, alertas
