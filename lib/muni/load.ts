import { readFile } from "fs/promises";
import path from "path";

export type MuniResumo = {
  data_coleta: string;
  gerado_em: string;
  run_id?: string;
  modo?: string;
  fontes_ok?: number;
  fontes_erro?: number;
  n_universo?: number;
  n_aprovados?: number;
  n_pendencia?: number;
  n_reprovados?: number;
  n_pendente_dados?: number;
  status_filtro?: Record<string, number>;
  top5?: Array<{
    cusip: string;
    yield_liquido_pct: number | null;
    motivo_rank: string;
    cupom_pct?: number | null;
    vencimento?: string;
    preco_ref?: number | null;
    ytw_ref_pct?: number | null;
    spread_curva_pb?: number | null;
    meses_cupom?: string;
    setor?: string;
    alertas?: string;
  }>;
  top10?: Array<Record<string, unknown>>;
  top10_sem_rating?: Array<Record<string, unknown>>;
  watchlist_linhas?: number;
  ust_as_of?: string | null;
  fms_as_of?: string | null;
  fontes_faltando?: Array<{ fonte: string; etapa: string; mensagem: string }>;
  mercado?: Record<string, number | null | undefined>;
  variacao_1d_pb?: Record<string, number>;
  setor_counts_carteira?: Record<string, number>;
};

export type MuniOportunidade = {
  rank: string;
  cusip: string;
  emissor: string;
  descricao: string;
  setor: string;
  estado: string;
  cupom_pct: string;
  vencimento: string;
  preco_ref: string;
  ytw_ref_pct: string;
  yield_liquido_pct: string;
  status_filtro: string;
  motivos: string;
  alertas: string;
  preenche_lacuna_meses: string;
  url: string;
};

const ROOT = path.join(process.cwd(), "data", "muni", "latest");

function parseCsv(text: string): Record<string, string>[] {
  const lines = text.trim().split(/\r?\n/);
  if (lines.length < 2) return [];
  const headers = splitCsvLine(lines[0]);
  return lines.slice(1).map((line) => {
    const cols = splitCsvLine(line);
    const row: Record<string, string> = {};
    headers.forEach((h, i) => {
      row[h] = cols[i] ?? "";
    });
    return row;
  });
}

function splitCsvLine(line: string): string[] {
  const out: string[] = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
      continue;
    }
    if (ch === "," && !inQuotes) {
      out.push(cur);
      cur = "";
      continue;
    }
    cur += ch;
  }
  out.push(cur);
  return out;
}

export async function loadMuniResumo(): Promise<MuniResumo | null> {
  try {
    const raw = await readFile(path.join(ROOT, "resumo.json"), "utf8");
    return JSON.parse(raw) as MuniResumo;
  } catch {
    return null;
  }
}

export async function loadMuniOportunidades(limit = 25): Promise<MuniOportunidade[]> {
  try {
    const raw = await readFile(path.join(ROOT, "oportunidades.csv"), "utf8");
    const rows = parseCsv(raw);
    const ranked = rows
      .filter((r) => r.status_filtro === "APROVADO" || r.status_filtro === "APROVADO_COM_PENDENCIA")
      .sort((a, b) => Number(a.rank || 9999) - Number(b.rank || 9999));
    return ranked.slice(0, limit).map((r) => ({
      rank: r.rank || "",
      cusip: r.cusip || "",
      emissor: r.emissor || "",
      descricao: r.descricao || "",
      setor: r.setor || "",
      estado: r.estado || "",
      cupom_pct: r.cupom_pct || "",
      vencimento: r.vencimento || "",
      preco_ref: r.preco_ref || "",
      ytw_ref_pct: r.ytw_ref_pct || "",
      yield_liquido_pct: r.yield_liquido_pct || "",
      status_filtro: r.status_filtro || "",
      motivos: r.motivos || "",
      alertas: r.alertas || "",
      preenche_lacuna_meses: r.preenche_lacuna_meses || "",
      url: r.url || "",
    }));
  } catch {
    return [];
  }
}

export async function loadMuniMercado(): Promise<Record<string, string>[]> {
  try {
    const raw = await readFile(path.join(ROOT, "mercado.csv"), "utf8");
    return parseCsv(raw);
  } catch {
    return [];
  }
}
