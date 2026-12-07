# Munis no Atlas

Classe **`fi_muni`** (tab **Munis**) + página **`/munis`** com o pulse diário de CUSIPs.

## O que entrou

| Peça | Path |
|------|------|
| Tab catálogo | `lib/catalog/asset-classes.ts` → `fi_muni` |
| ETFs muni | `lib/catalog/instruments.ts` (saíram de Treasuries/HY) |
| Aba motor | `motor/config/abas/fi_muni.json` (benchmark `MUB`) |
| Snapshot diário | `data/muni/latest/` (`resumo.json`, CSVs) |
| UI | `/munis` + nav Atlas |
| API | `GET /api/muni/resumo` (autenticado) |

## Atualizar o snapshot

No repo **muni-pulse** (Origin):

```bash
python -m coletor.main --modo producao --max-issue-pages 150
```

Copiar para o Atlas:

```bash
cp -R data/latest/* /path/to/Financial_Advisor/data/muni/latest/
```

O coletor completo continua no Origin (`fabiano-colombini/muni-pulse`). Aqui no Atlas fica o consumo para o relatório matinal e a sleeve Munis no Markets.

## Relação com o motor

- Markets ★ em ETFs `fi_muni` usa a aba motor `fi_muni` (regime IG proxy + scores vs MUB).
- Oportunidades CUSIP (ranking, filtros AMT/vencimento/carteira) vêm do coletor — ver `data/muni/latest/oportunidades.csv`.
