import type { MuniOportunidade, MuniResumo } from "@/lib/muni/load";

function fmt(n: number | null | undefined, digits = 3) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toFixed(digits);
}

export function MuniPulsePanel({
  resumo,
  top,
  mercadoHighlight,
}: {
  resumo: MuniResumo;
  top: MuniOportunidade[];
  mercadoHighlight: Array<{ serie: string; valor: string; unidade: string }>;
}) {
  const status = resumo.status_filtro ?? {};

  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <p className="text-xs uppercase tracking-[0.2em] text-zinc-500">Fixed income · tax-exempt</p>
        <h1 className="font-title text-2xl text-white sm:text-3xl">Munis</h1>
        <p className="max-w-2xl text-sm text-zinc-400">
          Daily pulse from the muni-pulse collector: market curves, ranked CUSIP opportunities, and
          watchlist context. Educational only — not regulated investment advice.
        </p>
        <p className="text-xs text-zinc-500">
          as of {resumo.data_coleta} · generated {resumo.gerado_em?.slice(0, 19) || "—"}
          {resumo.modo ? ` · ${resumo.modo}` : ""}
        </p>
      </header>

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          ["Approved", status.APROVADO ?? resumo.n_aprovados ?? 0],
          ["With pending", status.APROVADO_COM_PENDENCIA ?? resumo.n_pendencia ?? 0],
          ["Rejected", status.REPROVADO ?? resumo.n_reprovados ?? 0],
          ["Awaiting data", status.PENDENTE_DADOS ?? resumo.n_pendente_dados ?? 0],
        ].map(([label, value]) => (
          <div key={String(label)} className="border border-zinc-800 bg-zinc-950/60 px-4 py-3">
            <div className="text-xs text-zinc-500">{label}</div>
            <div className="mt-1 text-2xl text-white">{value}</div>
          </div>
        ))}
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-medium text-zinc-200">Market markers</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {mercadoHighlight.map((m) => (
            <div key={m.serie} className="border border-zinc-800 px-4 py-3">
              <div className="text-xs text-zinc-500">{m.serie}</div>
              <div className="mt-1 text-lg text-white">
                {m.valor}
                {m.unidade === "pct" ? "%" : m.unidade === "pb" ? " bp" : ""}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-medium text-zinc-200">Top opportunities</h2>
        {top.length === 0 ? (
          <p className="text-sm text-zinc-500">No approved CUSIPs in the latest snapshot.</p>
        ) : (
          <div className="overflow-x-auto border border-zinc-800">
            <table className="min-w-full text-left text-sm">
              <thead className="bg-zinc-950 text-xs uppercase tracking-wide text-zinc-500">
                <tr>
                  <th className="px-3 py-2">#</th>
                  <th className="px-3 py-2">CUSIP</th>
                  <th className="px-3 py-2">Name</th>
                  <th className="px-3 py-2">YTW</th>
                  <th className="px-3 py-2">Price</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Flags</th>
                </tr>
              </thead>
              <tbody>
                {top.map((row) => (
                  <tr key={row.cusip} className="border-t border-zinc-900">
                    <td className="px-3 py-2 text-zinc-500">{row.rank || "—"}</td>
                    <td className="px-3 py-2">
                      <a
                        href={row.url || `https://www.municipalbonds.com/bonds/issue/${row.cusip}`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sky-400 hover:text-sky-300"
                      >
                        {row.cusip}
                      </a>
                    </td>
                    <td className="max-w-[18rem] truncate px-3 py-2 text-zinc-300">
                      {row.emissor || row.descricao || "—"}
                    </td>
                    <td className="px-3 py-2">{row.ytw_ref_pct || "—"}</td>
                    <td className="px-3 py-2">{row.preco_ref || "—"}</td>
                    <td className="px-3 py-2 text-xs text-zinc-400">{row.status_filtro}</td>
                    <td className="max-w-[14rem] truncate px-3 py-2 text-xs text-zinc-500">
                      {[row.preenche_lacuna_meses === "S" ? "fills gap" : "", row.alertas]
                        .filter(Boolean)
                        .join(" · ") || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {resumo.top5 && resumo.top5.length > 0 ? (
        <section className="space-y-2">
          <h2 className="text-sm font-medium text-zinc-200">Rank rationale (top 5)</h2>
          <ul className="space-y-1 text-sm text-zinc-400">
            {resumo.top5.map((t) => (
              <li key={t.cusip}>
                <span className="text-zinc-200">{t.cusip}</span> · YTW liq {fmt(t.yield_liquido_pct)}% ·{" "}
                {t.motivo_rank}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <p className="text-xs text-zinc-600">
        Snapshot path: <code className="text-zinc-500">data/muni/latest/</code>. Refresh by running
        muni-pulse <code className="text-zinc-500">--modo producao</code> and copying latest CSVs.
        Munis ETFs also appear under Markets search tab <span className="text-zinc-400">Munis</span>.
      </p>
    </div>
  );
}
