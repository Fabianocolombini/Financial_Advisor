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

**Sim — agenda diária no GitHub deste repo:**

| Workflow | Quando (UTC) | Horário aproximado (America/Sao_Paulo) |
| --- | --- | --- |
| **Muni Daily** | seg–sex `10:30` e `23:30` | ~07:30 e ~20:30 |
| Motor Daily | todos os dias `06:00` | ~03:00 |

O job roda `muni/coletor`, publica em `data/muni/latest/` + `data/muni/historico/` e **commita** mesmo se alguma fonte falhar (`fontes_faltando` no `resumo.json`).

Disparo manual: GitHub → **Actions** → **Muni Daily** → **Run workflow**.

```bash
# local
cd muni && pip install -r requirements.txt
cp ../data/muni/watchlist.csv ./watchlist.csv
PYTHONPATH=. python -m coletor.main --modo producao --max-issue-pages 150
cp -R data/muni/latest/* ../data/muni/latest/
```

Canal principal de leitura: **Git** (`data/muni/latest/resumo.json` + CSVs), não o front Vercel.

## Watchlist real

CUSIPs de posição incluem Catholic `25483VE91`, Novant `837032CF6`, O'Hare `167591CJ3`, Nebraska `63968M2U2`, Montana `61212WQ40`, Maine `56052F4P7`.

Preencha `data_call` / `amt` faltantes em `enriquecimento_manual.csv` olhando `resumo.json` → `top10_sem_rating` na Fidelity.

## Relação com o motor

- Markets ★ em ETFs `fi_muni` usa a aba motor `fi_muni` (regime IG proxy + scores vs MUB).
- Oportunidades CUSIP (ranking, filtros AMT/vencimento/carteira) vêm do coletor — ver `data/muni/latest/oportunidades.csv`.
