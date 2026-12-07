# Motor outcomes (GitHub = canal principal)

O Motor Daily grava aqui o **resultado do dia** para leitura no repo (Claude, você, diffs).

| Arquivo | Conteúdo |
| --- | --- |
| `latest/outcome.md` | Resumo humano: classes, buy candidates, top tickers, drivers |
| `latest/resumo.json` | Mesmo conteúdo em JSON compacto |
| `latest/reports/` | Relatórios `.md` do dia (quando o daily gera) |
| `archive/YYYY-MM-DD.md` | Histórico diário |

O snapshot completo e o SQLite continuam opcionalmente no Vercel Blob (para o front).  
Para só ler o racional/outcome, use estes arquivos no GitHub.

## Atualizar

- Automático: GitHub Actions → **Motor Daily** (06:00 UTC) ou `workflow_dispatch`
- Só republicar do Blob: Actions → **Motor Outcome from Blob**
- Local: `npm run motor:daily && npm run motor:export-outcome`
