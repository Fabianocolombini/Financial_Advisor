# Atlas motor outcome — aguardando primeira execução

O canal principal de leitura do motor é este diretório no GitHub.

Na próxima execução do **Motor Daily** (Actions → Run workflow, ou cron 06:00 UTC), este arquivo será substituído por:

- scores por classe (sleeve)
- buy / add candidates
- top tickers
- drivers

Também: `resumo.json` e cópia em `../archive/YYYY-MM-DD.md`.

```bash
# local (se já tiver snapshot)
npm run motor:daily
npm run motor:export-outcome
```
