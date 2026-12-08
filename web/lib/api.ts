// Comunicação com o servidor do painel (pasta api/ do repositório).

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export const PAINEL_ANTIGO = process.env.NEXT_PUBLIC_PAINEL_ANTIGO || "";

const CHAVE = "duo_sessao";

export type Sessao = { token: string; usuario: string; conta: number; expira_em: number };

export function lerSessao(): Sessao | null {
  if (typeof window === "undefined") return null;
  try {
    const s = JSON.parse(window.localStorage.getItem(CHAVE) || "null") as Sessao | null;
    if (!s || !s.token || s.expira_em * 1000 < Date.now()) return null;
    return s;
  } catch {
    return null;
  }
}

export function salvarSessao(s: Sessao) {
  window.localStorage.setItem(CHAVE, JSON.stringify(s));
}

export function sair() {
  window.localStorage.removeItem(CHAVE);
  window.location.href = "/login";
}

export class ErroApi extends Error {
  status: number;
  constructor(status: number, mensagem: string) {
    super(mensagem);
    this.status = status;
  }
}

async function pedir<T>(caminho: string, init?: RequestInit): Promise<T> {
  const s = lerSessao();
  let r: Response;
  try {
    r = await fetch(`${API_URL}${caminho}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(s ? { Authorization: `Bearer ${s.token}` } : {}),
        ...(init?.headers || {}),
      },
    });
  } catch {
    throw new ErroApi(0, "Não foi possível falar com o servidor. Ele pode estar acordando: tente de novo em alguns segundos.");
  }
  if (r.status === 401 && !caminho.startsWith("/api/login")) {
    sair();
    throw new ErroApi(401, "Sessão expirada.");
  }
  if (!r.ok) {
    let msg = `Erro ${r.status}`;
    try {
      const j = await r.json();
      if (typeof j.detail === "string") msg = j.detail;
    } catch {}
    throw new ErroApi(r.status, msg);
  }
  return (await r.json()) as T;
}

export function qs(p: Record<string, string | number | undefined | null>) {
  const u = new URLSearchParams();
  Object.entries(p).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  });
  return u.toString();
}

export const api = {
  login: (usuario: string, senha: string) =>
    pedir<Sessao>("/api/login", { method: "POST", body: JSON.stringify({ usuario, senha }) }),
  eu: () => pedir<Eu>("/api/eu"),
  resumo: (p: { inicio: string; fim: string; agrupar: string; skus?: string }) => pedir<Resumo>(`/api/resumo?${qs(p)}`),
  alertas: (p: { inicio: string; fim: string }) => pedir<Alerta[]>(`/api/alertas?${qs(p)}`),
  ranking: (p: { inicio: string; fim: string; criterio: string }) => pedir<Ranking>(`/api/ranking?${qs(p)}`),
  produtos: () => pedir<Produto[]>("/api/produtos"),
  calculadoraBase: (sku?: string) => pedir<CalcBase>(`/api/calculadora/base?${qs({ sku })}`),
};

// ------------------------------------------------------------------ tipos das respostas
export type Eu = {
  usuario: string;
  conta: number;
  mercado_livre: { id: number; apelido: string } | null;
  atualizado: string | null;
};

export type Indicador = { valor: number | null; anterior: number | null; variacao: number | null };

export type Resumo = {
  vazio: boolean;
  periodo: { inicio: string; fim: string; anterior_inicio: string; anterior_fim: string };
  indicadores?: { receita: Indicador; lucro: Indicador; margem: Indicador; vendas: Indicador };
  totais?: Record<string, number | null>;
  lucro_por_venda?: number | null;
  cascata?: { chave: string; rotulo: string; valor: number; pct: number | null }[];
  serie?: { inicio: string; rotulo: string; receita: number; lucro: number; vendas: number }[];
};

export type Alerta =
  | { tipo: "margem_baixa"; nivel: string; sku: string; nome: string | null; margem: number; unidades: number; lucro: number }
  | { tipo: "sem_custo"; nivel: string; quantidade: number; skus: string[] }
  | { tipo: "cancelamentos"; nivel: string; quantidade: number; taxa: number | null; taxa_anterior: number | null };

export type ItemRanking = {
  posicao: number;
  sku: string;
  nome: string | null;
  foto: string | null;
  unidades: number;
  vendas: number;
  preco_medio: number | null;
  receita: number;
  publicidade: number;
  lucro: number;
  margem: number | null;
  curva: "A" | "B" | "C";
  participacao: number;
  sem_custo: number;
};

export type Ranking = {
  vazio: boolean;
  criterio: string;
  totais?: Record<string, number | null>;
  curva_abc?: { A: number; B: number; C: number };
  itens: ItemRanking[];
};

export type Produto = { sku: string; nome: string | null; anuncio: string | null; foto: string | null; custo: number | null };

export type CalcBase = {
  sku: string | null;
  nome: string | null;
  aliquota: number;
  tacos: number;
  historico: {
    vendas: number;
    unidades: number;
    preco_medio: number;
    comissao: number;
    frete: number;
    custo: number | null;
    desde: string;
    ate: string;
  } | null;
};
