#!/usr/bin/env python3
"""Gera outcome legível do motor para commit no GitHub (leitura humana / Claude).

Lê `motor/data/dashboard-snapshot.json` (produzido no daily ou baixado do Blob)
e grava:

- data/motor/latest/outcome.md
- data/motor/latest/resumo.json
- data/motor/archive/YYYY-MM-DD.md  (cópia do dia)

Não grava o snapshot completo nem o SQLite (continuam no Blob).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MOTOR_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT = MOTOR_ROOT / "data" / "dashboard-snapshot.json"
OUT_DIR = REPO_ROOT / "data" / "motor" / "latest"
ARCHIVE_DIR = REPO_ROOT / "data" / "motor" / "archive"


def _f(v: object, digits: int = 2) -> str:
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def build_resumo(snapshot: dict) -> dict:
    classes = snapshot.get("classes") or {}
    tickers = snapshot.get("tickers") or {}
    quality = snapshot.get("quality") or {}

    class_rows = []
    for class_id, cls in sorted(classes.items(), key=lambda kv: -(kv[1].get("allocationScore") or kv[1].get("score") or 0)):
        class_rows.append(
            {
                "classId": class_id,
                "label": cls.get("label") or class_id,
                "score": cls.get("score"),
                "allocationScore": cls.get("allocationScore"),
                "stage": cls.get("stage"),
                "stageLabel": cls.get("stageLabel"),
                "allocationAction": cls.get("allocationAction"),
                "entryValidated": cls.get("entryValidated"),
                "rationale": cls.get("rationale"),
                "dominantIndicator": cls.get("dominantIndicator"),
            }
        )

    ticker_rows = sorted(
        tickers.values(),
        key=lambda t: float(t.get("score") or 0),
        reverse=True,
    )
    top_tickers = [
        {
            "symbol": t.get("symbol"),
            "classId": t.get("classId"),
            "score": t.get("score"),
            "stageLabel": t.get("stageLabel"),
            "allocationAction": t.get("allocationAction"),
            "entryTiming": t.get("entryTiming"),
            "instrumentQuality": t.get("instrumentQuality"),
            "entryValidated": t.get("entryValidated"),
            "rationale": t.get("rationale"),
        }
        for t in ticker_rows[:25]
    ]
    buy_now = [
        t
        for t in ticker_rows
        if t.get("entryValidated")
        and str(t.get("entryTiming") or "").lower() in {"buy", "buy more", "add", "accumulate"}
    ][:15]
    if not buy_now:
        buy_now = [
            t
            for t in ticker_rows
            if t.get("entryValidated") and str(t.get("allocationAction") or "").lower() in {
                "overweight",
                "buy",
                "accumulate",
            }
        ][:15]

    return {
        "asOf": snapshot.get("asOf"),
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": "motor/dashboard-snapshot.json",
        "qualityOk": bool(quality.get("ok", True)),
        "qualityIssues": quality.get("issues") or [],
        "qualityWarnings": quality.get("warnings") or [],
        "nClasses": len(classes),
        "nTickers": len(tickers),
        "classes": class_rows,
        "topTickers": top_tickers,
        "buyCandidates": [
            {
                "symbol": t.get("symbol"),
                "classId": t.get("classId"),
                "score": t.get("score"),
                "entryTiming": t.get("entryTiming"),
                "allocationAction": t.get("allocationAction"),
                "rationale": t.get("rationale"),
            }
            for t in buy_now
        ],
    }


def render_markdown(resumo: dict, snapshot: dict) -> str:
    lines: list[str] = []
    as_of = resumo.get("asOf") or "unknown"
    lines.append(f"# Atlas motor outcome — {as_of}")
    lines.append("")
    lines.append(
        "Snapshot diário do motor (scores de classe + tickers). "
        "Educacional — não é assessoria de investimento regulada."
    )
    lines.append("")
    lines.append(f"- **asOf:** `{as_of}`")
    lines.append(f"- **gerado em:** `{resumo.get('generatedAt')}`")
    lines.append(f"- **classes:** {resumo.get('nClasses')} · **tickers:** {resumo.get('nTickers')}")
    lines.append(
        f"- **quality:** {'OK' if resumo.get('qualityOk') else 'ISSUES'} "
        f"({len(resumo.get('qualityIssues') or [])} issues, "
        f"{len(resumo.get('qualityWarnings') or [])} warnings)"
    )
    lines.append("")

    if resumo.get("qualityIssues"):
        lines.append("## Quality issues")
        for issue in resumo["qualityIssues"]:
            lines.append(f"- {issue}")
        lines.append("")

    lines.append("## Classes (sleeve)")
    lines.append("")
    lines.append("| Classe | Score | Action | Stage | Validated | Racional |")
    lines.append("| --- | ---: | --- | --- | --- | --- |")
    for c in resumo.get("classes") or []:
        lines.append(
            "| {label} | {score} | {action} | {stage} | {ok} | {rationale} |".format(
                label=c.get("label") or c.get("classId"),
                score=_f(c.get("allocationScore") if c.get("allocationScore") is not None else c.get("score")),
                action=c.get("allocationAction") or "—",
                stage=c.get("stageLabel") or c.get("stage") or "—",
                ok="yes" if c.get("entryValidated") else "no",
                rationale=(c.get("rationale") or "—").replace("|", "/"),
            )
        )
    lines.append("")

    lines.append("## Buy / add candidates")
    lines.append("")
    buys = resumo.get("buyCandidates") or []
    if not buys:
        lines.append("_Nenhum ticker com entrada validada no filtro atual._")
    else:
        lines.append("| Symbol | Class | Score | Timing | Action | Racional |")
        lines.append("| --- | --- | ---: | --- | --- | --- |")
        for t in buys:
            lines.append(
                "| {sym} | {cls} | {score} | {timing} | {action} | {rationale} |".format(
                    sym=t.get("symbol"),
                    cls=t.get("classId"),
                    score=_f(t.get("score")),
                    timing=t.get("entryTiming") or "—",
                    action=t.get("allocationAction") or "—",
                    rationale=(t.get("rationale") or "—").replace("|", "/"),
                )
            )
    lines.append("")

    lines.append("## Top tickers by score")
    lines.append("")
    lines.append("| Symbol | Class | Score | Stage | Timing | Validated |")
    lines.append("| --- | --- | ---: | --- | --- | --- |")
    for t in resumo.get("topTickers") or []:
        lines.append(
            "| {sym} | {cls} | {score} | {stage} | {timing} | {ok} |".format(
                sym=t.get("symbol"),
                cls=t.get("classId"),
                score=_f(t.get("score")),
                stage=t.get("stageLabel") or "—",
                timing=t.get("entryTiming") or "—",
                ok="yes" if t.get("entryValidated") else "no",
            )
        )
    lines.append("")

    # Drivers por classe (top 3 indicadores)
    lines.append("## Class drivers (top indicators)")
    lines.append("")
    for class_id, cls in sorted((snapshot.get("classes") or {}).items()):
        inds = (cls.get("indicators") or [])[:3]
        if not inds:
            continue
        bits = []
        for ind in inds:
            bits.append(
                f"{ind.get('name') or ind.get('id')}={_f(ind.get('value'))}"
                f" (contrib {_f(ind.get('contribution'), 3)})"
            )
        lines.append(f"- **{cls.get('label') or class_id}:** " + "; ".join(bits))
    lines.append("")

    lines.append("## Onde está o resto")
    lines.append("")
    lines.append("- **Canal principal (este repo):** `data/motor/latest/` + `data/motor/archive/`")
    lines.append("- Relatórios do dia (se gerados): `data/motor/latest/reports/`")
    lines.append("- Snapshot completo + SQLite (opcional, front Vercel): Blob `motor/dashboard-snapshot.json`, `motor/historico.db`")
    lines.append("")
    return "\n".join(lines)


def export(snapshot_path: Path) -> tuple[Path, Path]:
    if not snapshot_path.is_file():
        raise FileNotFoundError(
            f"Snapshot ausente: {snapshot_path}. Rode motor:daily ou baixe do Blob."
        )
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    resumo = build_resumo(snapshot)
    md = render_markdown(resumo, snapshot)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    outcome_path = OUT_DIR / "outcome.md"
    resumo_path = OUT_DIR / "resumo.json"
    outcome_path.write_text(md, encoding="utf-8")
    resumo_path.write_text(json.dumps(resumo, indent=2, ensure_ascii=False), encoding="utf-8")

    as_of = resumo.get("asOf") or "unknown"
    archive_path = ARCHIVE_DIR / f"{as_of}.md"
    archive_path.write_text(md, encoding="utf-8")
    # also keep dated resumo
    (ARCHIVE_DIR / f"{as_of}.json").write_text(
        json.dumps(resumo, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(f"[export_github_outcome] → {outcome_path}")
    print(f"[export_github_outcome] → {resumo_path}")
    print(f"[export_github_outcome] archive → {archive_path}")
    return outcome_path, resumo_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Export motor outcome for GitHub")
    parser.add_argument(
        "--snapshot",
        default=str(DEFAULT_SNAPSHOT),
        help="Path to dashboard-snapshot.json",
    )
    args = parser.parse_args()
    try:
        export(Path(args.snapshot))
    except Exception as e:
        print(f"[export_github_outcome] ERRO: {e}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
