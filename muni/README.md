# Coletor muni (vendored)

Cópia do pipeline **muni-pulse** para rodar no GitHub Actions deste repo (Atlas).

| Path | Uso |
| --- | --- |
| `watchlist.csv` | Espelho de `../data/muni/watchlist.csv` (Actions sincroniza antes da coleta) |
| `data/enriquecimento_manual.csv` | Rating / call / AMT |
| `config/` | Regras, ranking, setores, estados |
| `coletor/` | Pipeline Python |

## Local

```bash
cd muni
pip install -r requirements.txt
cp ../data/muni/watchlist.csv ./watchlist.csv
PYTHONPATH=. python -m coletor.main --modo producao --max-issue-pages 150
cp -R data/muni/latest/* ../data/muni/latest/
```

## Agenda

Workflow **Muni Daily** (`.github/workflows/muni-daily.yml`):

- seg–sex **10:30 UTC** e **23:30 UTC**
- dispara manual: Actions → Muni Daily → Run workflow
