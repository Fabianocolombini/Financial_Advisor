from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

import pandas as pd


def empty_to_blank(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = out.where(pd.notnull(out), "")
    # nunca gravar literal None/nan/n/a/-
    for c in out.columns:
        out[c] = out[c].map(lambda x: "" if str(x).lower() in {"none", "nan", "n/a", "-"} else x)
    return out


def read_csv(path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame(columns=columns or [])
    try:
        df = pd.read_csv(path, dtype=object)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=columns or [])
    if columns:
        for c in columns:
            if c not in df.columns:
                df[c] = ""
        df = df[columns]
    return df.fillna("")


def write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = empty_to_blank(df)
    # sempre grava header — evita EmptyDataError em re-leituras de arquivo vazio
    out.to_csv(path, index=False)


def upsert_rows(
    path: Path,
    new_rows: pd.DataFrame | list[dict[str, Any]],
    key_cols: list[str],
    columns: list[str],
) -> pd.DataFrame:
    new_df = pd.DataFrame(new_rows)
    for c in columns:
        if c not in new_df.columns:
            new_df[c] = ""
    new_df = new_df[columns]
    old = read_csv(path, columns)
    if old.empty:
        merged = new_df
    else:
        if not new_df.empty:
            keys = new_df[key_cols].astype(str).agg("||".join, axis=1)
            old_keys = old[key_cols].astype(str).agg("||".join, axis=1)
            kept = old[~old_keys.isin(set(keys))]
            merged = pd.concat([kept, new_df], ignore_index=True)
        else:
            merged = old
    write_csv(path, merged)
    return merged


def append_ocorrencia(negocios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Numera negócios idênticos na mesma página."""
    counts: dict[str, int] = {}
    out = []
    for row in negocios:
        base = "|".join(
            [
                str(row.get("cusip", "")),
                str(row.get("data_hora_negocio", "")),
                str(row.get("preco", "")),
                str(row.get("volume_face_usd", "")),
                str(row.get("tipo_negocio", "")),
            ]
        )
        counts[base] = counts.get(base, 0) + 1
        r = dict(row)
        r["ocorrencia"] = counts[base]
        out.append(r)
    return out


HISTORICO_FILES = ("mercado", "oportunidades", "carteira_precos")


def _day_slice(df: pd.DataFrame, data_coleta: str) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    if "data_coleta" in df.columns:
        return df[df["data_coleta"].astype(str) == data_coleta].copy()
    if "data_hora_execucao" in df.columns:
        return df[df["data_hora_execucao"].astype(str).str.startswith(data_coleta)].copy()
    return df.copy()


def append_historico(
    historico_dir: Path,
    data_coleta: str,
    frames: dict[str, pd.DataFrame],
) -> None:
    """Append-only: acrescenta o dia em historico/*.csv sem apagar dias anteriores."""
    historico_dir.mkdir(parents=True, exist_ok=True)
    for name in HISTORICO_FILES:
        day = _day_slice(frames.get(name, pd.DataFrame()), data_coleta)
        path = historico_dir / f"{name}.csv"
        if day.empty:
            if not path.exists():
                # header mínimo para o arquivo existir
                write_csv(path, pd.DataFrame(columns=["data_coleta"]))
            continue
        old = read_csv(path, columns=list(day.columns))
        if not old.empty and "data_coleta" in old.columns:
            old = old[old["data_coleta"].astype(str) != data_coleta]
            merged = pd.concat([old, day], ignore_index=True)
        else:
            merged = day
        write_csv(path, merged)


_LATEST_DEFAULT_COLS: dict[str, list[str]] = {
    "mercado": ["data_coleta", "as_of", "serie", "valor", "unidade", "fonte", "as_of_ust", "as_of_fms"],
    "oportunidades": ["data_coleta", "rank", "cusip", "emissor", "descricao", "setor", "estrutura", "estado"],
    "carteira_precos": [
        "data_coleta",
        "cusip",
        "status_watchlist",
        "ultimo_preco",
        "ultimo_yield_pct",
        "data_ultimo_negocio",
        "tipo_ultimo_negocio",
        "preco_proxy",
        "delta_curva_pb",
        "fonte",
    ],
    "atividade": [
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
    "noticias": [
        "data_coleta",
        "publicado_em",
        "titulo",
        "fonte_noticia",
        "url_final",
        "termo_busca",
        "emissor_watchlist",
    ],
    "coleta_log": [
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
}


def write_latest(
    data_dir: Path,
    data_coleta: str,
    gerado_em: str,
    frames: dict[str, pd.DataFrame],
    resumo: dict[str, Any],
) -> None:
    """Publica snapshot do dia em data/latest e data/muni/latest (+ historico append)."""
    targets = [data_dir / "latest", data_dir / "muni" / "latest"]
    for latest in targets:
        latest.mkdir(parents=True, exist_ok=True)
        for name in ["mercado", "oportunidades", "carteira_precos", "atividade", "noticias", "coleta_log"]:
            src = frames.get(name, pd.DataFrame())
            day = _day_slice(src, data_coleta)
            if day.empty:
                cols = list(src.columns) if not src.empty else _LATEST_DEFAULT_COLS.get(name, ["data_coleta"])
                day = pd.DataFrame(columns=cols)
            write_csv(latest / f"{name}.csv", day)
        (latest / "resumo.json").write_text(
            json.dumps(resumo, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        # espelha enriquecimento_manual na pasta publicada (leitura no Atlas)
        src_enriq = data_dir / "enriquecimento_manual.csv"
        if not src_enriq.exists():
            # produção usa data/enriquecimento_manual.csv na raiz do data_dir pai? main grava em DATA
            alt = Path(__file__).resolve().parents[1] / "data" / "enriquecimento_manual.csv"
            src_enriq = alt if alt.exists() else src_enriq
        if src_enriq.exists() and src_enriq.stat().st_size > 0:
            write_csv(latest / "enriquecimento_manual.csv", read_csv(src_enriq))

    append_historico(data_dir / "muni" / "historico", data_coleta, frames)
    # também sob data/historico para compat
    append_historico(data_dir / "historico", data_coleta, frames)


FORBIDDEN_COLS = {"quantidade", "custo", "preco_custo", "custo_principal_usd"}


def assert_no_private_columns(data_dir: Path) -> None:
    for path in data_dir.rglob("*.csv"):
        if path.stat().st_size == 0:
            continue
        try:
            cols = set(pd.read_csv(path, nrows=0).columns.str.lower())
        except pd.errors.EmptyDataError:
            continue
        bad = cols & FORBIDDEN_COLS
        if bad:
            raise AssertionError(f"{path} contém colunas privadas: {bad}")
