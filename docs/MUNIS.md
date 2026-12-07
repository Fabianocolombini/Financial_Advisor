# Munis no Atlas

Classe **`fi_muni`** (tab **Munis**) + página **`/munis`** com o pulse diário de CUSIPs.

## O que entrou

| Peça | Path |
|------|------|
| Tab catálogo | `lib/catalog/asset-classes.ts` → `fi_muni` |
| ETFs muni | `lib/catalog/instruments.ts` (saíram de Treasuries/HY) |
| Aba motor | `motor/config/abas/fi_muni.json` (benchmark `MUB`) |
| Snapshot diário | `data/muni/latest/` (`resumo.json`, CSVs) |
| Histórico append-only | `data/muni/historico/{mercado,oportunidades,carteira_precos}.csv` |
| Watchlist | `data/muni/watchlist.csv` |
| Rating/call manual | `data/muni/enriquecimento_manual.csv` (+ cópia em `latest/`) |
| UI | `/munis` + nav Atlas |
| API | `GET /api/muni/resumo` (autenticado) |

## Atualizar o snapshot (automático)

No repo **muni-pulse** (Origin), o workflow **coleta-diaria-munis** roda seg–sex e **commita** `data/muni/latest/` + `data/muni/historico/` mesmo se alguma fonte falhar (`fontes_faltando` no `resumo.json`).

```bash
# local
python -m coletor.main --modo producao --max-issue-pages 150
```

Espelhar no Atlas (este repo):

```bash
cp -R ../muni-pulse/data/muni/latest/* data/muni/latest/
cp -R ../muni-pulse/data/muni/historico/* data/muni/historico/
cp ../muni-pulse/watchlist.csv data/muni/watchlist.csv
cp ../muni-pulse/data/enriquecimento_manual.csv data/muni/enriquecimento_manual.csv
```

Canal principal de leitura: **Git** (`data/muni/latest/outcome` via `resumo.json` + CSVs), não o front Vercel.

## Watchlist real

CUSIPs de posição incluem Catholic `25483VE91`, Novant `837032CF6`, O'Hare `167591CJ3`, Nebraska `63968M2U2`, Montana `61212WQ40`, Maine `56052F4P7`.

Preencha `data_call` / `amt` faltantes em `enriquecimento_manual.csv` olhando `resumo.json` → `top10_sem_rating` na Fidelity.

## Relação com o motor

- Markets ★ em ETFs `fi_muni` usa a aba motor `fi_muni` (regime IG proxy + scores vs MUB).
- Oportunidades CUSIP (ranking, filtros AMT/vencimento/carteira) vêm do coletor — ver `data/muni/latest/oportunidades.csv`.
