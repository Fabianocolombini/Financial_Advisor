from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from coletor.dates import business_days_back, meses_cupom_from_vencimento
from coletor.filtros import avaliar, load_regras, normalizar_setor


def load_ranking(path: str | Path = "config/ranking.yaml") -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def interpolate_curve(points: dict[int, float], years: float) -> float | None:
    if not points:
        return None
    xs = sorted(points)
    if years <= xs[0]:
        return points[xs[0]]
    if years >= xs[-1]:
        return points[xs[-1]]
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        if x0 <= years <= x1:
            y0, y1 = points[x0], points[x1]
            w = (years - x0) / (x1 - x0)
            return y0 + w * (y1 - y0)
    return None


def pick_curve_points(mercado_map: dict[str, float], rating_sp: str, rating_moodys: str) -> tuple[str, dict[int, float]]:
    text = f"{rating_sp} {rating_moodys}".upper()
    if "AAA" in text or rating_moodys.lower() == "aaa":
        key = "AAA"
    elif "AA" in rating_sp or rating_moodys.lower().startswith("aa"):
        key = "AA"
    else:
        key = "A"
    prefix = f"FMS_{key}_"
    pts = {}
    for yr in (10, 20, 30):
        v = mercado_map.get(f"{prefix}{yr}")
        if v is not None:
            pts[yr] = float(v)
    return key, pts


def years_to_maturity(vencimento: str, as_of: str) -> float | None:
    if not vencimento or not as_of:
        return None
    try:
        from datetime import date

        a = date.fromisoformat(as_of)
        b = date.fromisoformat(vencimento)
        return max((b - a).days / 365.25, 0.0)
    except ValueError:
        return None


def meses_cobertura_watchlist(watchlist: pd.DataFrame) -> set[str]:
    ativos = watchlist[watchlist["status"].isin(["POSICAO", "COMPRA_A_CONFIRMAR"])]
    covered: set[str] = set()
    for _, row in ativos.iterrows():
        meses = str(row.get("meses_cupom") or "")
        if not meses and row.get("vencimento"):
            meses = meses_cupom_from_vencimento(str(row["vencimento"]))
        if meses:
            covered.add(meses)
    return covered


def setor_counts(watchlist: pd.DataFrame) -> dict[str, int]:
    ativos = watchlist[watchlist["status"].isin(["POSICAO", "COMPRA_A_CONFIRMAR"])]
    counts: dict[str, int] = {}
    for _, row in ativos.iterrows():
        s = normalizar_setor(str(row.get("setor") or ""))
        if not s:
            continue
        counts[s] = counts.get(s, 0) + 1
    return counts


def round_yield(v: float | None) -> float | str:
    return "" if v is None else round(float(v), 3)


def round_spread(v: float | None) -> float | str:
    return "" if v is None else round(float(v), 1)


def build_oportunidades(
    *,
    data_coleta: str,
    universo: pd.DataFrame,
    negocios: pd.DataFrame,
    watchlist: pd.DataFrame,
    mercado_map: dict[str, float],
    regras: dict[str, Any] | None = None,
    ranking_cfg: dict[str, Any] | None = None,
) -> pd.DataFrame:
    regras = regras or load_regras()
    ranking_cfg = ranking_cfg or load_ranking()
    covered = meses_cobertura_watchlist(watchlist)
    counts = setor_counts(watchlist)
    wl_status = {
        str(r["id"]).upper(): str(r["status"])
        for _, r in watchlist.iterrows()
        if str(r.get("id_tipo", "")) in {"CUSIP", "FIDELITY_ID"} or len(str(r["id"])) == 9
    }
    # notas com "CUSIP real" → tratar como COMPRA_A_CONFIRMAR
    for _, r in watchlist.iterrows():
        notas = str(r.get("notas") or "")
        cid = str(r.get("id") or "").upper()
        if "CUSIP real" in notas and cid:
            wl_status[cid] = wl_status.get(cid) or "COMPRA_A_CONFIRMAR"
            if str(r.get("status")) == "COMPRA_A_CONFIRMAR":
                wl_status[cid] = "COMPRA_A_CONFIRMAR"

    from datetime import date

    cutoff = business_days_back(date.fromisoformat(data_coleta), int(regras["dias_negocio_max"]))

    rows: list[dict[str, Any]] = []
    if negocios.empty:
        candidatos = set(universo["cusip"].astype(str)) if not universo.empty else set()
    else:
        neg = negocios.copy()
        neg["dia"] = neg["data_hora_negocio"].astype(str).str[:10]
        recent = neg[neg["dia"] >= cutoff.isoformat()]
        candidatos = set(recent["cusip"].astype(str)) | set(
            universo.loc[universo["emissao_nova"] == "S", "cusip"].astype(str)
            if not universo.empty and "emissao_nova" in universo.columns
            else []
        )

    uni = universo.set_index("cusip") if not universo.empty else pd.DataFrame()

    pen = ranking_cfg.get("penalidade_concentracao") or {}
    pen_limiar = int(pen.get("limiar", 3))
    pen_pts = float(pen.get("pontos_yield", 0.15))

    for cusip in sorted(candidatos):
        u = uni.loc[cusip].to_dict() if cusip in uni.index else {"cusip": cusip}
        neg_c = (
            negocios[negocios["cusip"].astype(str) == cusip].copy()
            if not negocios.empty
            else pd.DataFrame()
        )
        if not neg_c.empty:
            neg_c["dia"] = neg_c["data_hora_negocio"].astype(str).str[:10]
            recent = neg_c[neg_c["dia"] >= cutoff.isoformat()]
        else:
            recent = pd.DataFrame()

        tipo_preco = ""
        preco_ref = None
        ytw_ref = None
        tem_preco_ref_valido = False
        if not recent.empty:
            retail_buy = recent[
                (recent["tipo_negocio"] == "CLIENTE_COMPROU") & (recent["lote"] == "VAREJO")
            ]
            if not retail_buy.empty:
                preco_ref = float(pd.to_numeric(retail_buy["preco"], errors="coerce").mean())
                ytw_ref = float(pd.to_numeric(retail_buy["yield_pct"], errors="coerce").mean())
                tipo_preco = "CLIENTE_COMPROU_VAREJO"
                tem_preco_ref_valido = True
            else:
                inter = recent[recent["tipo_negocio"] == "INTERDEALER"]
                if not inter.empty:
                    preco_ref = float(pd.to_numeric(inter["preco"], errors="coerce").mean()) + 0.5
                    ytw_ref = float(pd.to_numeric(inter["yield_pct"], errors="coerce").mean())
                    tipo_preco = "INTERDEALER_AJUSTADO"
                    tem_preco_ref_valido = True

        # preço/yield da página do título (universo) como última chance só se já buscamos issue
        if not tem_preco_ref_valido and str(u.get("fonte_atributos") or "").find("municipalbonds_issue") >= 0:
            # sem negócio válido → PENDENTE_DADOS via tem_preco_ref_valido=False
            pass

        tributavel = u.get("tributavel") or ""
        yield_liq = None
        if ytw_ref is not None:
            yield_liq = ytw_ref * float(regras.get("aliquota_liquida", 0.72)) if tributavel == "S" else ytw_ref

        curve_key, pts = pick_curve_points(
            mercado_map, str(u.get("rating_sp") or ""), str(u.get("rating_moodys") or "")
        )
        yrs = years_to_maturity(str(u.get("vencimento") or ""), data_coleta)
        y_curve = interpolate_curve(pts, yrs) if yrs is not None else None
        spread = None
        if ytw_ref is not None and y_curve is not None:
            spread = (ytw_ref - y_curve) * 100

        meses = meses_cupom_from_vencimento(str(u.get("vencimento") or ""))
        preenche = "S" if meses and meses not in covered else ("N" if meses else "")

        setor_norm = normalizar_setor(str(u.get("setor") or ""))
        q_setor = counts.get(setor_norm, 0)

        titulo = {
            "cusip": cusip,
            "vencimento": u.get("vencimento") or "",
            "cupom_pct": u.get("cupom_pct") if u.get("cupom_pct") not in (None, "") else "",
            "ytw_ref_pct": ytw_ref,
            "preco_ref": preco_ref,
            "tem_preco_ref_valido": tem_preco_ref_valido,
            "amt": u.get("amt") or "",
            "tributavel": tributavel,
            "rating_apenas_seguro": u.get("rating_apenas_seguro") or "",
            "rating_sp": u.get("rating_sp") or "",
            "rating_moodys": u.get("rating_moodys") or "",
            "rating_fitch": u.get("rating_fitch") or "",
            "setor": u.get("setor") or "",
            "data_call": u.get("data_call") or "",
            "resgate_extraordinario": u.get("resgate_extraordinario") or "",
            "tem_negocio_recente": not recent.empty or tem_preco_ref_valido,
        }
        carteira = {"setor_counts": counts, "watchlist_status": wl_status}
        status, motivos, alertas = avaliar(titulo, carteira, regras)

        rating_resumo = "/".join(
            x for x in [u.get("rating_moodys") or "", u.get("rating_sp") or "", u.get("rating_fitch") or ""] if x
        )

        rows.append(
            {
                "data_coleta": data_coleta,
                "rank": "",
                "cusip": cusip,
                "emissor": u.get("emissor") or "",
                "descricao": u.get("descricao") or "",
                "setor": u.get("setor") or "",
                "estrutura": u.get("estrutura") or "",
                "estado": u.get("estado") or "",
                "cupom_pct": u.get("cupom_pct") if u.get("cupom_pct") not in (None, "") else "",
                "vencimento": u.get("vencimento") or "",
                "data_call": u.get("data_call") or "",
                "rating_resumo": rating_resumo,
                "preco_ref": "" if preco_ref is None else round(preco_ref, 3),
                "ytw_ref_pct": round_yield(ytw_ref),
                "yield_liquido_pct": round_yield(yield_liq),
                "tipo_preco_ref": tipo_preco,
                "n_negocios_5d": int(len(recent)),
                "volume_5d_usd": ""
                if recent.empty
                else round(float(pd.to_numeric(recent["volume_face_usd"], errors="coerce").fillna(0).sum()), 2),
                "ultima_data_negocio": "" if recent.empty else str(recent["data_hora_negocio"].astype(str).max())[:10],
                "curva_ref": f"FMS_{curve_key}",
                "yield_curva_pct": round_yield(y_curve),
                "spread_curva_pb": round_spread(spread),
                "meses_cupom": meses,
                "preenche_lacuna_meses": preenche,
                "setor_qtd_carteira": q_setor,
                "emissao_nova": u.get("emissao_nova") or "N",
                "status_filtro": status,
                "motivos": "|".join(motivos),
                "alertas": "|".join(alertas),
                "url": u.get("url") or f"https://www.municipalbonds.com/bonds/issue/{cusip}",
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    aprov = df[df["status_filtro"].isin(["APROVADO", "APROVADO_COM_PENDENCIA"])].copy()
    if not aprov.empty:
        aprov["_preenche"] = aprov["preenche_lacuna_meses"].map(lambda x: 1 if x == "S" else 0)
        aprov["_nova"] = aprov["emissao_nova"].map(lambda x: 1 if x == "S" else 0)
        aprov["_yld"] = pd.to_numeric(aprov["yield_liquido_pct"], errors="coerce").fillna(-1e9)
        # penalidade de concentração setorial
        aprov["_pen"] = aprov.apply(
            lambda r: pen_pts if int(r.get("setor_qtd_carteira") or 0) >= pen_limiar else 0.0,
            axis=1,
        )
        aprov["_yld_rank"] = aprov["_yld"] - aprov["_pen"]
        aprov["_spd"] = pd.to_numeric(aprov["spread_curva_pb"], errors="coerce").fillna(-1e9)
        aprov = aprov.sort_values(
            ["_preenche", "_nova", "_yld_rank", "_spd"],
            ascending=[False, False, False, False],
        )
        aprov["rank"] = range(1, len(aprov) + 1)
        rank_map = dict(zip(aprov["cusip"], aprov["rank"]))
        df["rank"] = df["cusip"].map(lambda c: rank_map.get(c, ""))
    return df
