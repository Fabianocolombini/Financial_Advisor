import { MuniPulsePanel } from "@/components/muni/MuniPulsePanel";
import { loadMuniMercado, loadMuniOportunidades, loadMuniResumo } from "@/lib/muni/load";
import { getServerUserId } from "@/lib/server-user";

export const dynamic = "force-dynamic";

const HIGHLIGHT = ["UST_10a", "UST_30a", "FMS_A_30", "RATIO_AAA_30", "ETF_MUB_PRECO"];

export default async function MunisPage() {
  const userId = await getServerUserId();
  if (!userId) return null;

  const [resumo, top, mercado] = await Promise.all([
    loadMuniResumo(),
    loadMuniOportunidades(20),
    loadMuniMercado(),
  ]);

  if (!resumo) {
    return (
      <div className="space-y-3">
        <h1 className="font-title text-2xl text-white">Munis</h1>
        <p className="text-sm text-zinc-400">
          No muni snapshot found. Run the muni-pulse collector and copy{" "}
          <code className="text-zinc-300">data/latest/*</code> into{" "}
          <code className="text-zinc-300">data/muni/latest/</code>.
        </p>
      </div>
    );
  }

  const bySerie = new Map(mercado.map((r) => [r.serie, r]));
  const mercadoHighlight = HIGHLIGHT.map((serie) => {
    const row = bySerie.get(serie);
    return {
      serie,
      valor: row?.valor ?? (resumo.mercado?.[serie] != null ? String(resumo.mercado[serie]) : "—"),
      unidade: row?.unidade || "pct",
    };
  }).filter((m) => m.valor !== "—");

  return <MuniPulsePanel resumo={resumo} top={top} mercadoHighlight={mercadoHighlight} />;
}
