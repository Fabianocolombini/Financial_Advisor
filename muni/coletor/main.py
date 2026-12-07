from __future__ import annotations

import argparse
import traceback
import uuid
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from coletor.dates import now_ny, today_ny
from coletor.fontes import fms as fms_src
from coletor.fontes import municipalbonds as mb_src
from coletor.fontes import noticias as news_src
from coletor.fontes import treasury as ust_src
from coletor.fontes import yahoo as yahoo_src
from coletor.httputil import clear_cache
from coletor.ranking import build_oportunidades, setor_counts
from coletor.saida import append_ocorrencia, assert_no_private_columns, read_csv, upsert_rows, write_csv, write_latest
from coletor.universo import (
    apply_watchlist_overrides,
    classificar_setor,
    detectar_estrutura,
    ensure_vencimento,
    extrair_estado,
    load_enriquecimento,
    merge_enriquecimento,
    precisa_pagina_titulo,
    upsert_universo,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TEST_DATA = ROOT / "tests" / "output"


def log_row(
    logs: list[dict[str, Any]],
    *,
    run_id: str,
    modo: str,
    fonte: str,
    etapa: str,
    status: str,
    linhas: int,
    mensagem: str,
    t0: float,
) -> None:
    logs.append(
        {
            "data_hora_execucao": now_ny().isoformat(),
            "run_id": run_id,
            "modo": modo,
            "fonte": fonte,
            "etapa": etapa,
            "status": status,
            "linhas": linhas,
            "mensagem": (mensagem or "")[:500],
            "duracao_s": round(time.monotonic() - t0, 3),
        }
    )


def load_watchlist(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"watchlist não encontrada: {path}")
    df = pd.read_csv(path, dtype=object).fillna("")
    if len(df) < 10:
        raise ValueError(f"watchlist com {len(df)} linhas (< 10) — abortando")
    return df


def validate_producao_watchlist(watchlist: pd.DataFrame) -> None:
    ids = [str(r["id"]).upper() for _, r in watchlist.iterrows()]
    if len(ids) != len(set(ids)):
        raise ValueError("watchlist com ids duplicados")
    if len(watchlist) < 10:
        raise ValueError("watchlist de produção precisa de pelo menos 10 linhas")


def round_ratio(v: float | None) -> float | None:
    return None if v is None else round(float(v), 1)


def derive_mercado(rows: list[dict[str, Any]], data_coleta: str) -> list[dict[str, Any]]:
    by = {r["serie"]: r for r in rows}
    out = list(rows)

    def add(serie: str, valor: float | None, as_of: str, fonte: str = "derivado", unidade: str = "pct") -> None:
        if valor is None:
            return
        out.append(
            {
                "data_coleta": data_coleta,
                "as_of": as_of,
                "serie": serie,
                "valor": valor,
                "unidade": unidade,
                "fonte": fonte,
            }
        )

    ust10 = by.get("UST_10a")
    ust30 = by.get("UST_30a")
    aaa10 = by.get("FMS_AAA_10")
    aaa30 = by.get("FMS_AAA_30")
    a30 = by.get("FMS_A_30")

    def same_day_as_of(a: dict | None, b: dict | None) -> str | None:
        if a and b and a.get("as_of") and a["as_of"] == b.get("as_of"):
            return a["as_of"]
        return None

    if aaa10 and ust10 and aaa10.get("valor") and ust10.get("valor"):
        as_of = same_day_as_of(aaa10, ust10)
        if as_of:
            add("RATIO_AAA_10", round_ratio((aaa10["valor"] / ust10["valor"]) * 100), as_of)
        else:
            add(
                "RATIO_AAA_10",
                round_ratio((aaa10["valor"] / ust10["valor"]) * 100),
                aaa10.get("as_of") or data_coleta,
            )
            out[-1]["as_of_ust"] = ust10.get("as_of", "")
            out[-1]["as_of_fms"] = aaa10.get("as_of", "")

    if aaa30 and ust30 and aaa30.get("valor") and ust30.get("valor"):
        as_of = same_day_as_of(aaa30, ust30)
        if as_of:
            add("RATIO_AAA_30", round_ratio((aaa30["valor"] / ust30["valor"]) * 100), as_of)
        else:
            add(
                "RATIO_AAA_30",
                round_ratio((aaa30["valor"] / ust30["valor"]) * 100),
                aaa30.get("as_of") or data_coleta,
            )
            out[-1]["as_of_ust"] = ust30.get("as_of", "")
            out[-1]["as_of_fms"] = aaa30.get("as_of", "")

    if ust30:
        add("UST_30a_LIQ", round(ust30["valor"] * 0.72, 3), ust30["as_of"])
    if a30 and aaa30:
        as_of = same_day_as_of(a30, aaa30) or a30.get("as_of") or data_coleta
        add("SPREAD_A_AAA_30", round((a30["valor"] - aaa30["valor"]) * 100, 1), as_of, unidade="pb")
    return out


def build_carteira_precos(
    data_coleta: str,
    watchlist: pd.DataFrame,
    negocios: pd.DataFrame,
    prev_precos: pd.DataFrame,
) -> pd.DataFrame:
    """Uma linha por id da watchlist (19 ids) — nenhum CUSIP fora dela."""
    rows = []
    for _, w in watchlist.iterrows():
        wid = str(w["id"]).upper()
        cusip = wid
        neg = (
            negocios[negocios["cusip"].astype(str) == cusip]
            if not negocios.empty and str(w.get("id_tipo")) == "CUSIP"
            else pd.DataFrame()
        )
        ultimo_preco = ultimo_yield = data_ultimo = tipo_ultimo = ""
        fonte = ""
        preco_proxy = ""
        delta = ""

        if not neg.empty:
            ordered = neg.copy()
            ordered["_inst"] = ordered["lote"].map(lambda x: 0 if x == "INSTITUCIONAL" else 1)
            ordered = ordered.sort_values(["data_hora_negocio", "_inst"], ascending=[False, True])
            top = ordered.iloc[0]
            ultimo_preco = top.get("preco", "")
            ultimo_yield = top.get("yield_pct", "")
            data_ultimo = str(top.get("data_hora_negocio", ""))[:10]
            tipo_ultimo = top.get("tipo_negocio", "")
            fonte = "NEGOCIO"

        if fonte != "NEGOCIO" or str(data_ultimo) != data_coleta:
            prev = ""
            if not prev_precos.empty:
                p = prev_precos[prev_precos["cusip"].astype(str) == cusip]
                if not p.empty:
                    p = p.sort_values("data_coleta").iloc[-1]
                    prev = p.get("ultimo_preco") or p.get("preco_proxy") or ""
            if prev == "":
                prev = w.get("preco_ref") or ""
            if fonte != "NEGOCIO" and prev != "":
                preco_proxy = prev
                fonte = fonte or "REF_WATCHLIST"

        rows.append(
            {
                "data_coleta": data_coleta,
                "cusip": cusip,
                "status_watchlist": w.get("status", ""),
                "ultimo_preco": ultimo_preco if ultimo_preco not in (None, "nan") else "",
                "ultimo_yield_pct": ultimo_yield if ultimo_yield not in (None, "nan") else "",
                "data_ultimo_negocio": data_ultimo,
                "tipo_ultimo_negocio": tipo_ultimo,
                "preco_proxy": preco_proxy,
                "delta_curva_pb": delta,
                "fonte": fonte,
            }
        )
    return pd.DataFrame(rows)


def _enrich_attrs(row: dict[str, Any]) -> dict[str, Any]:
    desc = str(row.get("descricao") or row.get("emissor") or "")
    if not row.get("setor"):
        row["setor"] = classificar_setor(desc)
    if not row.get("estado"):
        row["estado"] = extrair_estado(desc)
    if not row.get("estrutura"):
        row["estrutura"] = detectar_estrutura(desc)
    return row


def _prioridade_prefetch(yield_pct: Any) -> float:
    try:
        return float(yield_pct)
    except (TypeError, ValueError):
        return -1.0


def run_coleta(
    *,
    modo: str = "producao",
    data_coleta: str | None = None,
    fixtures: dict[str, str] | None = None,
    max_issue_pages: int = 150,
    skip_yahoo: bool | None = None,
    skip_news: bool | None = None,
    watchlist_path: Path | None = None,
    data_dir: Path | None = None,
    agora: datetime | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    if modo not in {"producao", "teste"}:
        raise ValueError("modo deve ser 'producao' ou 'teste'")

    clear_cache()
    fixtures = fixtures or {}
    if modo == "producao" and fixtures:
        raise ValueError("modo producao não pode usar tests/fixtures/")

    data_coleta = data_coleta or today_ny().isoformat()
    gerado_em = now_ny().isoformat()
    run_id = run_id or str(uuid.uuid4())
    agora = agora or now_ny()

    if modo == "teste":
        out_dir = data_dir or TEST_DATA
        skip_yahoo = True if skip_yahoo is None else skip_yahoo
        skip_news = True if skip_news is None else skip_news
        wl_path = watchlist_path or ROOT / "watchlist.csv"
    else:
        out_dir = data_dir or DATA
        skip_yahoo = False if skip_yahoo is None else skip_yahoo
        skip_news = False if skip_news is None else skip_news
        wl_path = watchlist_path or ROOT / "watchlist.csv"
        if "tests/fixtures" in str(wl_path):
            raise ValueError("produção não lê watchlist de tests/fixtures/")

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "latest").mkdir(parents=True, exist_ok=True)

    watchlist = load_watchlist(wl_path)
    if modo == "producao":
        validate_producao_watchlist(watchlist)

    wl_ids = {str(r["id"]).upper() for _, r in watchlist.iterrows()}

    logs: list[dict[str, Any]] = []
    mercado_rows: list[dict[str, Any]] = []
    negocios_rows: list[dict[str, Any]] = []
    atividade_rows: list[dict[str, Any]] = []
    universo_novos: list[dict[str, Any]] = []
    active_rows: list[dict[str, Any]] = []

    def L(fonte: str, etapa: str, status: str, linhas: int, msg: str, t0: float) -> None:
        log_row(
            logs,
            run_id=run_id,
            modo=modo,
            fonte=fonte,
            etapa=etapa,
            status=status,
            linhas=linhas,
            mensagem=msg,
            t0=t0,
        )

    # Treasury
    t0 = time.monotonic()
    try:
        rows = ust_src.fetch_treasury(data_coleta, fixture=fixtures.get("treasury"))
        mercado_rows.extend(rows)
        L("treasury", "fetch", "OK", len(rows), "", t0)
    except Exception as e:
        L("treasury", "fetch", "ERRO", 0, str(e), t0)

    # FMS
    t0 = time.monotonic()
    try:
        rows = fms_src.fetch_fms(data_coleta, fixture=fixtures.get("fms"))
        mercado_rows.extend(rows)
        L("fms", "fetch", "OK", len(rows), "", t0)
    except Exception as e:
        L("fms", "fetch", "ERRO", 0, str(e), t0)

    # Yahoo (ligado em produção)
    if not skip_yahoo:
        t0 = time.monotonic()
        try:
            rows = yahoo_src.fetch_etfs(data_coleta)
            mercado_rows.extend(rows)
            L("yahoo", "etfs", "OK", len(rows), "", t0)
        except Exception as e:
            L("yahoo", "etfs", "ERRO", 0, str(e), t0)
    else:
        L("yahoo", "etfs", "PULADO", 0, "skip_yahoo", time.monotonic())

    mercado_rows = derive_mercado(mercado_rows, data_coleta)
    mercado_map = {
        r["serie"]: float(r["valor"])
        for r in mercado_rows
        if r.get("valor") not in ("", None) and r.get("serie")
    }

    # MunicipalBonds recent
    t0 = time.monotonic()
    try:
        recent = mb_src.fetch_recent(data_coleta, fixture=fixtures.get("recent"), agora=agora)
        for r in recent:
            ensure_vencimento(r)
            negocios_rows.append(
                {
                    "data_coleta": r["data_coleta"],
                    "data_hora_negocio": r["data_hora_negocio"],
                    "data_inferida": r.get("data_inferida", ""),
                    "cusip": r["cusip"],
                    "preco": r.get("preco"),
                    "yield_pct": r.get("yield_pct"),
                    "volume_face_usd": r.get("volume_face_usd"),
                    "tipo_negocio": r.get("tipo_negocio"),
                    "lote": r.get("lote"),
                    "origem_pagina": "recent",
                    "url": r.get("url") or "",
                }
            )
            universo_novos.append(
                _enrich_attrs(
                    {
                        "cusip": r["cusip"],
                        "emissor": "",
                        "descricao": r.get("descricao") or "",
                        "estado": "",
                        "setor": "",
                        "estrutura": "",
                        "cupom_pct": r.get("cupom_pct") if r.get("cupom_pct") not in (None, "") else "",
                        "vencimento": r.get("vencimento") or "",
                        "vencimento_dia_inferido": r.get("vencimento_dia_inferido") or "",
                        "data_call": "",
                        "preco_call": "",
                        "rating_moodys": "",
                        "rating_sp": "",
                        "rating_fitch": "",
                        "rating_apenas_seguro": "",
                        "amt": "S" if "amt" in (r.get("descricao") or "").lower() else "",
                        "tributavel": "S" if "taxable" in (r.get("descricao") or "").lower() else "",
                        "emissao_nova": "",
                        "data_emissao": "",
                        "fonte_atributos": "municipalbonds_recent",
                        "atualizado_em": data_coleta,
                        "url": r.get("url") or "",
                    }
                )
            )
        L("municipalbonds", "recent", "OK", len(recent), "", t0)
    except Exception as e:
        L("municipalbonds", "recent", "ERRO", 0, str(e), t0)

    # Most active → atividade.csv (NÃO negocios)
    t0 = time.monotonic()
    try:
        active = mb_src.fetch_most_active(data_coleta, fixture=fixtures.get("active"))
        active_rows = active
        for r in active:
            ensure_vencimento(r)
            atividade_rows.append(
                {
                    "data_coleta": data_coleta,
                    "as_of": r.get("as_of") or data_coleta,
                    "cusip": r["cusip"],
                    "n_negocios": r.get("n_negocios"),
                    "volume_face_usd": r.get("volume_face_usd"),
                    "preco": r.get("preco"),
                    "yield_pct": r.get("yield_pct"),
                    "vencimento": r.get("vencimento") or "",
                    "descricao": r.get("descricao") or "",
                    "url": r.get("url") or "",
                }
            )
            emissao_nova = ""
            fonte_attr = "municipalbonds_most_active"
            n = r.get("n_negocios")
            preco = r.get("preco")
            if n is not None and float(n) > 40 and preco is not None and 98 <= float(preco) <= 102:
                emissao_nova = "S"
                fonte_attr += "|heuristica_most_active"
            universo_novos.append(
                _enrich_attrs(
                    {
                        "cusip": r["cusip"],
                        "emissor": "",
                        "descricao": r.get("descricao") or "",
                        "estado": "",
                        "setor": "",
                        "estrutura": "",
                        "cupom_pct": "",
                        "vencimento": r.get("vencimento") or "",
                        "vencimento_dia_inferido": r.get("vencimento_dia_inferido") or "",
                        "data_call": "",
                        "preco_call": "",
                        "rating_moodys": "",
                        "rating_sp": "",
                        "rating_fitch": "",
                        "rating_apenas_seguro": "",
                        "amt": "S" if "amt" in (r.get("descricao") or "").lower() else "",
                        "tributavel": "S" if "taxable" in (r.get("descricao") or "").lower() else "",
                        "emissao_nova": emissao_nova,
                        "data_emissao": "",
                        "fonte_atributos": fonte_attr,
                        "atualizado_em": data_coleta,
                        "url": r.get("url") or "",
                    }
                )
            )
        L("municipalbonds", "most_active", "OK", len(active), "", t0)
    except Exception as e:
        L("municipalbonds", "most_active", "ERRO", 0, str(e), t0)

    # Watchlist → universo
    for _, r in watchlist.iterrows():
        if str(r.get("id_tipo")) != "CUSIP":
            continue
        universo_novos.append(
            _enrich_attrs(
                {
                    "cusip": str(r["id"]).upper(),
                    "emissor": r.get("emissor") or "",
                    "descricao": r.get("descricao") or "",
                    "estado": r.get("estado") or "",
                    "setor": r.get("setor") or "",
                    "estrutura": "",
                    "cupom_pct": r.get("cupom_pct") or "",
                    "vencimento": r.get("vencimento") or "",
                    "vencimento_dia_inferido": "",
                    "data_call": r.get("data_call") or "",
                    "preco_call": r.get("preco_call") or "",
                    "rating_moodys": r.get("rating_moodys") or "",
                    "rating_sp": r.get("rating_sp") or "",
                    "rating_fitch": r.get("rating_fitch") or "",
                    "rating_apenas_seguro": r.get("rating_apenas_seguro") or "",
                    "amt": r.get("amt") or "",
                    "tributavel": "",
                    "emissao_nova": "",
                    "data_emissao": "",
                    "fonte_atributos": "watchlist",
                    "atualizado_em": data_coleta,
                    "url": f"https://www.municipalbonds.com/bonds/issue/{str(r['id']).upper()}",
                }
            )
        )

    # Universo prévio (cache de atributos)
    existing_uni = read_csv(out_dir / "universo.csv")
    uni_cache = upsert_universo(existing_uni, [])
    cached_ok = set()
    if not uni_cache.empty:
        for _, row in uni_cache.iterrows():
            if not precisa_pagina_titulo(row):
                cached_ok.add(str(row["cusip"]).upper())

    # Pré-filtro: yield ≥ 4,90% e vencimento 2046–2056 ou desconhecido, até max_issue_pages
    candidatos_issue: list[tuple[float, str]] = []
    seen_c: set[str] = set()

    def consider(cusip: str, yld: Any, venc: str) -> None:
        c = cusip.upper()
        if c in seen_c or c in cached_ok:
            return
        y = _prioridade_prefetch(yld)
        if y < 4.90:
            return
        if venc and (venc < "2046-01-01" or venc > "2056-12-31"):
            return
        # vencimento desconhecido (vazio) também entra
        seen_c.add(c)
        candidatos_issue.append((y, c))

    for r in active_rows:
        consider(r["cusip"], r.get("yield_pct"), r.get("vencimento") or "")
    for r in negocios_rows:
        consider(r["cusip"], r.get("yield_pct"), "")
    for _, r in watchlist.iterrows():
        if str(r.get("id_tipo")) != "CUSIP":
            continue
        # DESCARTADO: não gasta cota de issue pages (muitos são exemplos / 404)
        if str(r.get("status")) == "DESCARTADO":
            continue
        consider(str(r["id"]), r.get("ytw_ref_pct") or 5.0, str(r.get("vencimento") or ""))

    for key in fixtures:
        if key.startswith("issue_"):
            c = key.replace("issue_", "").upper()
            candidatos_issue = [(y, x) for y, x in candidatos_issue if x != c]
            candidatos_issue.append((99.0, c))
            seen_c.add(c)

    candidatos_issue.sort(key=lambda x: -x[0])
    ordered = [c for _, c in candidatos_issue][:max_issue_pages]

    t0 = time.monotonic()
    issue_ok = 0
    for cusip in ordered:
        fix = fixtures.get(f"issue_{cusip}") or fixtures.get(f"issue_{cusip.lower()}")
        try:
            attrs, trades = mb_src.fetch_issue(cusip, data_coleta, fixture=fix, agora=agora)
            attrs = _enrich_attrs(attrs)
            for u in universo_novos:
                if u["cusip"] == cusip and u.get("emissao_nova") == "S":
                    attrs["emissao_nova"] = "S"
                    attrs["fonte_atributos"] = (attrs.get("fonte_atributos") or "") + "|heuristica_most_active"
            # se a página do título trouxe preço via trades, usa como negócios reais
            negocios_rows.extend(trades)
            universo_novos.append(attrs)
            issue_ok += 1
        except Exception as e:
            L("municipalbonds", f"issue:{cusip}", "ERRO", 0, str(e), time.monotonic())
    L(
        "municipalbonds",
        "issues",
        "OK" if issue_ok == len(ordered) else ("PARCIAL" if issue_ok else "ERRO"),
        issue_ok,
        f"{issue_ok}/{len(ordered)}",
        t0,
    )

    # Notícias
    noticias_rows: list[dict[str, Any]] = []
    if not skip_news:
        t0 = time.monotonic()
        try:
            emissores = [
                str(r["emissor"])
                for _, r in watchlist.iterrows()
                if str(r.get("status")) in {"POSICAO", "COMPRA_A_CONFIRMAR", "CANDIDATO"} and r.get("emissor")
            ]
            noticias_rows = news_src.fetch_noticias(data_coleta, emissores)
            L("noticias", "rss", "OK", len(noticias_rows), "", t0)
        except Exception as e:
            L("noticias", "rss", "ERRO", 0, str(e), t0)
    else:
        L("noticias", "rss", "PULADO", 0, "skip_news", time.monotonic())

    # Persist mercado
    mercado_cols = ["data_coleta", "as_of", "serie", "valor", "unidade", "fonte", "as_of_ust", "as_of_fms"]
    for r in mercado_rows:
        r.setdefault("as_of_ust", "")
        r.setdefault("as_of_fms", "")
    mercado_df = upsert_rows(
        out_dir / "mercado.csv",
        mercado_rows,
        key_cols=["as_of", "serie", "fonte"],
        columns=mercado_cols,
    )

    # Negócios (sem most_active)
    negocios_clean = []
    for r in append_ocorrencia(negocios_rows):
        if r.get("origem_pagina") == "most_active":
            continue
        # rejeitar futuros
        dh = str(r.get("data_hora_negocio") or "")
        if dh and dh > gerado_em:
            continue
        negocios_clean.append(
            {
                "data_coleta": r.get("data_coleta", data_coleta),
                "data_hora_negocio": r.get("data_hora_negocio", ""),
                "data_inferida": r.get("data_inferida", ""),
                "cusip": r.get("cusip", ""),
                "preco": r.get("preco", ""),
                "yield_pct": "" if r.get("yield_pct") in (None, "") else round(float(r["yield_pct"]), 3),
                "volume_face_usd": r.get("volume_face_usd", ""),
                "tipo_negocio": r.get("tipo_negocio", ""),
                "lote": r.get("lote", ""),
                "origem_pagina": r.get("origem_pagina", ""),
                "url": r.get("url", ""),
                "ocorrencia": r.get("ocorrencia", 1),
            }
        )
    negocios_df = upsert_rows(
        out_dir / "negocios.csv",
        negocios_clean,
        key_cols=["cusip", "data_hora_negocio", "preco", "volume_face_usd", "tipo_negocio", "ocorrencia"],
        columns=[
            "data_coleta",
            "data_hora_negocio",
            "data_inferida",
            "cusip",
            "preco",
            "yield_pct",
            "volume_face_usd",
            "tipo_negocio",
            "lote",
            "origem_pagina",
            "url",
            "ocorrencia",
        ],
    )

    # Atividade
    upsert_rows(
        out_dir / "atividade.csv",
        atividade_rows,
        key_cols=["as_of", "cusip"],
        columns=[
            "data_coleta",
            "as_of",
            "cusip",
            "n_negocios",
            "volume_face_usd",
            "preco",
            "yield_pct",
            "vencimento",
            "descricao",
            "url",
        ],
    )

    # Universo
    uni = upsert_universo(existing_uni, universo_novos)
    # watchlist e enriquecimento manual têm prioridade (rating/call/estado corretos)
    uni = apply_watchlist_overrides(uni, watchlist)
    enriq_path = (DATA if modo == "producao" else out_dir) / "enriquecimento_manual.csv"
    if modo == "producao":
        enriq_path = DATA / "enriquecimento_manual.csv"
    else:
        # teste: usa o do repo se existir
        enriq_path = DATA / "enriquecimento_manual.csv"
    uni = merge_enriquecimento(uni, load_enriquecimento(enriq_path))
    if not uni.empty:
        uni["setor"] = uni.apply(
            lambda r: r["setor"] if r.get("setor") else classificar_setor(str(r.get("descricao") or "")),
            axis=1,
        )
        # re-infere estado sempre que a descrição permitir (corrige SC fantasma de "SERIES C")
        def _estado_row(r: Any) -> str:
            inferred = extrair_estado(str(r.get("descricao") or "") + " " + str(r.get("emissor") or ""))
            return inferred or str(r.get("estado") or "")

        uni["estado"] = uni.apply(_estado_row, axis=1)
        # segunda passagem: watchlist estado vence de novo após inferência
        uni = apply_watchlist_overrides(uni, watchlist)
        uni["estrutura"] = uni.apply(
            lambda r: r["estrutura"]
            if r.get("estrutura")
            else detectar_estrutura(str(r.get("descricao") or "")),
            axis=1,
        )
    write_csv(out_dir / "universo.csv", uni)

    # Oportunidades
    opes = build_oportunidades(
        data_coleta=data_coleta,
        universo=uni,
        negocios=negocios_df,
        watchlist=watchlist,
        mercado_map=mercado_map,
    )
    ope_cols = list(opes.columns) if not opes.empty else [
        "data_coleta",
        "rank",
        "cusip",
        "emissor",
        "descricao",
        "setor",
        "estrutura",
        "estado",
        "cupom_pct",
        "vencimento",
        "data_call",
        "rating_resumo",
        "preco_ref",
        "ytw_ref_pct",
        "yield_liquido_pct",
        "tipo_preco_ref",
        "n_negocios_5d",
        "volume_5d_usd",
        "ultima_data_negocio",
        "curva_ref",
        "yield_curva_pct",
        "spread_curva_pb",
        "meses_cupom",
        "preenche_lacuna_meses",
        "setor_qtd_carteira",
        "emissao_nova",
        "status_filtro",
        "motivos",
        "alertas",
        "url",
    ]
    upsert_rows(
        out_dir / "oportunidades.csv",
        opes.to_dict(orient="records") if not opes.empty else [],
        key_cols=["data_coleta", "cusip"],
        columns=ope_cols,
    )

    # Carteira preços — exatamente os ids da watchlist
    prev_cp = read_csv(out_dir / "carteira_precos.csv")
    # em produção: limpar CUSIPs fora da watchlist do dia
    cp = build_carteira_precos(data_coleta, watchlist, negocios_df, prev_cp)
    cp_ids = set(cp["cusip"].astype(str).str.upper()) if not cp.empty else set()
    if modo == "producao" and cp_ids - wl_ids:
        raise ValueError(f"carteira_precos com CUSIPs fora da watchlist: {cp_ids - wl_ids}")
    # substituir dia inteiro
    old_cp = read_csv(out_dir / "carteira_precos.csv")
    if not old_cp.empty:
        old_cp = old_cp[old_cp["data_coleta"].astype(str) != data_coleta]
        # também remove lixo histórico fora da watchlist em produção
        if modo == "producao":
            old_cp = old_cp[old_cp["cusip"].astype(str).str.upper().isin(wl_ids)]
        merged_cp = pd.concat([old_cp, cp], ignore_index=True) if not cp.empty else old_cp
    else:
        merged_cp = cp
    write_csv(out_dir / "carteira_precos.csv", merged_cp)

    # Noticias — substitui o dia inteiro (evita acumular ruído de filtros antigos)
    news_cols = [
        "data_coleta",
        "publicado_em",
        "titulo",
        "fonte_noticia",
        "url_final",
        "termo_busca",
        "emissor_watchlist",
    ]
    old_news = read_csv(out_dir / "noticias.csv", news_cols)
    if not old_news.empty and "data_coleta" in old_news.columns:
        old_news = old_news[old_news["data_coleta"].astype(str) != data_coleta]
    new_news = pd.DataFrame(noticias_rows)
    for c in news_cols:
        if c not in new_news.columns:
            new_news[c] = ""
    if not new_news.empty:
        new_news = new_news[news_cols]
    merged_news = (
        pd.concat([old_news, new_news], ignore_index=True)
        if not old_news.empty or not new_news.empty
        else pd.DataFrame(columns=news_cols)
    )
    write_csv(out_dir / "noticias.csv", merged_news)

    # Log
    upsert_rows(
        out_dir / "coleta_log.csv",
        logs,
        key_cols=["run_id", "fonte", "etapa"],
        columns=[
            "data_hora_execucao",
            "run_id",
            "modo",
            "fonte",
            "etapa",
            "status",
            "linhas",
            "mensagem",
            "duracao_s",
        ],
    )

    opes_day = read_csv(out_dir / "oportunidades.csv")
    opes_day = opes_day[opes_day["data_coleta"] == data_coleta] if not opes_day.empty else opes_day

    def _count(status: str) -> int:
        if opes_day.empty:
            return 0
        return int((opes_day["status_filtro"] == status).sum())

    status_counts = {
        "APROVADO": _count("APROVADO"),
        "APROVADO_COM_PENDENCIA": _count("APROVADO_COM_PENDENCIA"),
        "REPROVADO": _count("REPROVADO"),
        "PENDENTE_DADOS": _count("PENDENTE_DADOS"),
    }

    top = (
        opes_day[opes_day["status_filtro"].isin(["APROVADO", "APROVADO_COM_PENDENCIA"])].copy()
        if not opes_day.empty
        else pd.DataFrame()
    )
    top10 = []
    if not top.empty:
        top["_r"] = pd.to_numeric(top["rank"], errors="coerce")
        top = top.sort_values("_r")
        for _, r in top.head(10).iterrows():
            motivo = []
            if r.get("emissao_nova") == "S":
                motivo.append("emissao_nova")
            if r.get("preenche_lacuna_meses") == "S":
                motivo.append("preenche_lacuna_meses")

            def _num_or_none(v: Any) -> float | None:
                if v in ("", None):
                    return None
                try:
                    return float(v)
                except (TypeError, ValueError):
                    return None

            top10.append(
                {
                    "cusip": r["cusip"],
                    "emissor": r.get("emissor") or "",
                    "cupom_pct": _num_or_none(r.get("cupom_pct")),
                    "vencimento": r.get("vencimento") or "",
                    "preco_ref": _num_or_none(r.get("preco_ref")),
                    "ytw_ref_pct": _num_or_none(r.get("ytw_ref_pct")),
                    "yield_liquido_pct": _num_or_none(r.get("yield_liquido_pct")),
                    "spread_curva_pb": _num_or_none(r.get("spread_curva_pb")),
                    "meses_cupom": r.get("meses_cupom") or "",
                    "setor": r.get("setor") or "",
                    "estado": r.get("estado") or "",
                    "status_filtro": r.get("status_filtro") or "",
                    "alertas": r.get("alertas") or "",
                    "motivo_rank": "+".join(motivo) or "yield",
                }
            )

    # Top 10 sem rating — checklist Fidelity
    top_sem_rating: list[dict[str, Any]] = []
    if not opes_day.empty:
        sem = opes_day.copy()
        sem["_has_rating"] = sem["rating_resumo"].astype(str).str.strip().str.len().gt(0)
        sem = sem[~sem["_has_rating"]]
        sem["_yld"] = pd.to_numeric(sem.get("yield_liquido_pct", sem.get("ytw_ref_pct")), errors="coerce")
        sem = sem.sort_values("_yld", ascending=False)
        for _, r in sem.head(10).iterrows():
            top_sem_rating.append(
                {
                    "cusip": r["cusip"],
                    "emissor": r.get("emissor") or "",
                    "vencimento": r.get("vencimento") or "",
                    "ytw_ref_pct": float(r["ytw_ref_pct"])
                    if r.get("ytw_ref_pct") not in ("", None)
                    else None,
                    "status_filtro": r.get("status_filtro") or "",
                    "alertas": r.get("alertas") or "",
                    "url": r.get("url") or "",
                }
            )

    mercado_hist = read_csv(out_dir / "mercado.csv")
    # também olha historico publicado (variação entre dias)
    hist_mercado = read_csv(out_dir / "muni" / "historico" / "mercado.csv")
    if hist_mercado.empty:
        hist_mercado = read_csv(out_dir / "historico" / "mercado.csv")
    if not hist_mercado.empty:
        mercado_hist = (
            pd.concat([mercado_hist, hist_mercado], ignore_index=True)
            if not mercado_hist.empty
            else hist_mercado
        )

    variacao: dict[str, float] = {}
    for serie in ["UST_10a", "UST_30a", "FMS_A_30", "FMS_AAA_30", "RATIO_AAA_30"]:
        s = mercado_hist[mercado_hist["serie"] == serie].copy() if not mercado_hist.empty else pd.DataFrame()
        if s.empty:
            continue
        # dedupe por data_coleta (ou as_of) — última observação de cada dia
        if "data_coleta" in s.columns:
            s = s.sort_values(["data_coleta", "as_of"])
            s = s.groupby("data_coleta", as_index=False).tail(1)
            s = s.sort_values("data_coleta")
        else:
            s = s.sort_values("as_of")
        if len(s) >= 2:
            try:
                last = float(s.iloc[-1]["valor"])
                prev = float(s.iloc[-2]["valor"])
                # ratios já em %; yields em % → pb = Δ * 100
                variacao[serie] = round((last - prev) * 100, 1)
            except Exception:
                pass

    def _as_of(serie: str) -> str | None:
        rows = [r for r in mercado_rows if r.get("serie") == serie and r.get("as_of")]
        return rows[-1]["as_of"] if rows else None

    fontes_ok = sum(1 for l in logs if l["status"] == "OK")
    fontes_erro = sum(1 for l in logs if l["status"] == "ERRO")
    fontes_parcial = sum(1 for l in logs if l["status"] == "PARCIAL")
    fontes_faltando = [
        {"fonte": l["fonte"], "etapa": l["etapa"], "mensagem": l["mensagem"]}
        for l in logs
        if l["status"] in {"ERRO", "PARCIAL"}
    ]
    resumo = {
        "data_coleta": data_coleta,
        "gerado_em": gerado_em,
        "run_id": run_id,
        "modo": modo,
        "fontes_ok": fontes_ok,
        "fontes_erro": fontes_erro,
        "fontes_parcial": fontes_parcial,
        "fontes_faltando": fontes_faltando,
        "watchlist_linhas": int(len(watchlist)),
        "ust_as_of": _as_of("UST_10a") or _as_of("UST_30a"),
        "fms_as_of": _as_of("FMS_A_30") or _as_of("FMS_AAA_30"),
        "n_universo": int(len(uni)),
        "n_aprovados": status_counts["APROVADO"],
        "n_pendencia": status_counts["APROVADO_COM_PENDENCIA"],
        "n_reprovados": status_counts["REPROVADO"],
        "n_pendente_dados": status_counts["PENDENTE_DADOS"],
        "status_filtro": status_counts,
        "top5": top10[:5],  # compat
        "top10": top10,
        "top10_sem_rating": top_sem_rating,
        "mercado": {
            "UST_10a": mercado_map.get("UST_10a"),
            "UST_30a": mercado_map.get("UST_30a"),
            "FMS_A_30": mercado_map.get("FMS_A_30"),
            "RATIO_AAA_30": mercado_map.get("RATIO_AAA_30"),
        },
        "variacao_1d_pb": variacao,
        "setor_counts_carteira": setor_counts(watchlist),
    }

    frames = {
        "mercado": read_csv(out_dir / "mercado.csv"),
        "oportunidades": read_csv(out_dir / "oportunidades.csv"),
        "carteira_precos": read_csv(out_dir / "carteira_precos.csv"),
        "atividade": read_csv(out_dir / "atividade.csv"),
        "noticias": read_csv(out_dir / "noticias.csv"),
        "coleta_log": read_csv(out_dir / "coleta_log.csv"),
    }
    write_latest(out_dir, data_coleta, gerado_em, frames, resumo)
    assert_no_private_columns(out_dir)
    return resumo


def main() -> None:
    parser = argparse.ArgumentParser(description="Coletor diário de munis v2.1")
    parser.add_argument("--modo", choices=["producao", "teste"], default="producao")
    parser.add_argument("--data-coleta", default=None)
    parser.add_argument("--max-issue-pages", type=int, default=150)
    parser.add_argument("--skip-yahoo", action="store_true")
    parser.add_argument("--skip-news", action="store_true")
    parser.add_argument("--fixtures-dir", default=None, help="Só em --modo teste")
    parser.add_argument("--watchlist", default=None)
    args = parser.parse_args()

    fixtures: dict[str, str] = {}
    if args.fixtures_dir:
        if args.modo != "teste":
            raise SystemExit("--fixtures-dir só é permitido com --modo teste")
        d = Path(args.fixtures_dir)
        mapping = {
            "treasury": d / "treasury_yield.xml",
            "fms": d / "fms_2026-12-07.html",
            "recent": d / "recent_2026-12-07.html",
            "active": d / "most_active_2026-12-07.html",
        }
        for k, p in mapping.items():
            if p.exists():
                fixtures[k] = str(p)
        for p in d.glob("issue_*.html"):
            cusip = p.stem.replace("issue_", "").upper()
            fixtures[f"issue_{cusip}"] = str(p)

    try:
        resumo = run_coleta(
            modo=args.modo,
            data_coleta=args.data_coleta,
            fixtures=fixtures or None,
            max_issue_pages=args.max_issue_pages,
            skip_yahoo=True if args.skip_yahoo else None,
            skip_news=True if args.skip_news else None,
            watchlist_path=Path(args.watchlist) if args.watchlist else None,
        )
        print(resumo)
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)


if __name__ == "__main__":
    main()
