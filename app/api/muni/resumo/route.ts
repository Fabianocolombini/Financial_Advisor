import { NextResponse } from "next/server";
import { loadMuniMercado, loadMuniOportunidades, loadMuniResumo } from "@/lib/muni/load";
import { getServerUserId } from "@/lib/server-user";

export const dynamic = "force-dynamic";

export async function GET() {
  const userId = await getServerUserId();
  if (!userId) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }

  const [resumo, top, mercado] = await Promise.all([
    loadMuniResumo(),
    loadMuniOportunidades(15),
    loadMuniMercado(),
  ]);

  if (!resumo) {
    return NextResponse.json(
      { error: "snapshot muni ausente — rode o coletor muni-pulse e copie data/muni/latest" },
      { status: 404 },
    );
  }

  return NextResponse.json({ resumo, top, mercado });
}
