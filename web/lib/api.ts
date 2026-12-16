// Comunicação com o servidor do painel (pasta api/ do repositório).

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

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
  ultimaVenda: () => pedir<UltimaVenda>("/api/ultima-venda"),
  resumo: (p: { inicio: string; fim: string; agrupar: string; skus?: string }) => pedir<Resumo>(`/api/resumo?${qs(p)}`),
  alertas: (p: { inicio: string; fim: string }) => pedir<Alerta[]>(`/api/alertas?${qs(p)}`),
  ranking: (p: { inicio: string; fim: string; criterio: string }) => pedir<Ranking>(`/api/ranking?${qs(p)}`),
  produtos: () => pedir<Produto[]>("/api/produtos"),
  calculadoraBase: (sku?: string) => pedir<CalcBase>(`/api/calculadora/base?${qs({ sku })}`),

  // custos, imposto e publicidade
  custos: () => pedir<Custos>("/api/custos"),
  custoSku: (sku: string) => pedir<CustoSku>(`/api/custos/sku?${qs({ sku })}`),
  salvarCusto: (d: { sku: string; custo: number; vigencia: string; substituir?: boolean }) =>
    pedir<Ok>("/api/custos", { method: "POST", body: JSON.stringify(d) }),
  salvarCustos: (itens: { sku: string; custo: number; vigencia: string }[]) =>
    pedir<Ok>("/api/custos/lote", { method: "POST", body: JSON.stringify({ itens }) }),
  apagarCusto: (id: number) => pedir<Ok>(`/api/custos/${id}`, { method: "DELETE" }),
  impostos: () => pedir<Impostos>("/api/impostos"),
  salvarImposto: (d: { aliquota: number; vigencia: string }) =>
    pedir<Ok>("/api/impostos", { method: "POST", body: JSON.stringify(d) }),
  apagarImposto: (id: number) => pedir<Ok>(`/api/impostos/${id}`, { method: "DELETE" }),
  publicidade: () => pedir<Publicidade>("/api/publicidade"),
  salvarPublicidade: (d: { mes: string; sku: string; valor: number }) =>
    pedir<Ok>("/api/publicidade", { method: "POST", body: JSON.stringify(d) }),
  apagarPublicidade: (id: number) => pedir<Ok>(`/api/publicidade/${id}`, { method: "DELETE" }),
  ads: (p: { inicio: string; fim: string }) => pedir<PainelAds>(`/api/publicidade/ads?${qs(p)}`),
  adsBuscar: () => pedir<{ campanhas: number; anuncios: number; gasto: number; inicio: string; fim: string }>("/api/publicidade/ads/buscar", { method: "POST" }),
  adsCampanha: (id: string, d: { orcamento?: number; acos_alvo?: number; status?: "active" | "paused" }) =>
    pedir<Ok>(`/api/publicidade/ads/campanhas/${encodeURIComponent(id)}`, { method: "POST", body: JSON.stringify(d) }),
  adsAnuncio: (id: string, status: "active" | "paused") =>
    pedir<Ok>(`/api/publicidade/ads/anuncios/${encodeURIComponent(id)}`, { method: "POST", body: JSON.stringify({ status }) }),

  // vendas
  vendas: (p: { inicio: string; fim: string; filtro: string; busca?: string }) => pedir<Vendas>(`/api/vendas?${qs(p)}`),
  canceladas: (p: { inicio: string; fim: string; busca?: string; categoria?: string; motivo?: string }) =>
    pedir<Canceladas>(`/api/canceladas?${qs(p)}`),
  detalharCanceladas: (inicio: string, fim: string) =>
    pedir<{ detalhadas: number; faltam: number; erros: number }>("/api/canceladas/detalhar", { method: "POST", body: JSON.stringify({ inicio, fim }) }),
  importar: (arquivo: Blob, confirmar: boolean) =>
    pedir<Importacao>(`/api/vendas/importar?${qs({ confirmar: confirmar ? "true" : "" })}`, {
      method: "POST",
      body: arquivo,
      headers: { "Content-Type": "application/octet-stream" },
    }),

  // integrações
  integracoes: () => pedir<Integracoes>("/api/integracoes"),
  mlLink: () => pedir<{ url: string }>("/api/integracoes/ml/link", { method: "POST" }),
  mlConcluir: (code: string, state: string) =>
    pedir<{ ok: boolean; conta: ContaML | null }>("/api/integracoes/ml/concluir", { method: "POST", body: JSON.stringify({ code, state }) }),
  mlBuscar: (inicio: string, fim: string) =>
    pedir<ResultadoBusca>("/api/integracoes/ml/buscar", { method: "POST", body: JSON.stringify({ inicio, fim }) }),
  mlDesconectar: () => pedir<Ok>("/api/integracoes/ml/desconectar", { method: "POST" }),
};

/** Avisa o menu (selo de produtos sem custo, conta conectada) que algo mudou. */
export function avisarMudanca() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event("duo:mudou"));
}

// ------------------------------------------------------------------ tipos das respostas
/** Venda mais recente da conta (horário de Brasília) e há quantos minutos ela entrou. */
export type UltimaVenda = {
  ultima_venda: string | null;
  minutos: number | null;
  agora: string;
  ultima_busca: string | null;
  ultimo_resultado: string | null;
};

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
  custo_atual?: number | null;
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

export type Ok = { ok: boolean };

export type ProdutoCusto = {
  sku: string;
  nome: string | null;
  foto: string | null;
  custo: number | null;
  desde: string | null;
  registros: number;
  primeira_venda: string;
  ultima_venda: string;
  unidades: number;
  vendas_sem_custo: number;
  sem_custo_desde: string | null;
};

export type Custos = { vazio: boolean; produtos: ProdutoCusto[]; sem_custo: ProdutoCusto[] };

export type CustoSku = {
  sku: string;
  nome: string | null;
  historico: { id: number; vigencia_inicio: string; custo: number }[];
  vendas_por_dia: { dia: string; vendas: number }[];
  primeira_venda: string | null;
};

export type Impostos = { itens: { id: number; vigencia_inicio: string; aliquota: number }[]; primeira_venda: string | null };

export type Publicidade = {
  itens: { id: number; mes: string; sku: string; nome: string | null; valor: number }[];
  meses: string[];
  por_mes: { mes: string; total: number; receita: number | null; tacos: number | null }[];
  skus: { sku: string; nome: string | null }[];
};

export type SituacaoAds = "saudavel" | "acos_alto" | "sem_vendas" | "parado";

export type AnuncioAds = {
  item_id: string;
  titulo: string | null;
  foto: string | null;
  status: string | null;
  campanha_id: string | null;
  campanha: string | null;
  skus: string[];
  gasto: number;
  cliques: number;
  impressoes: number;
  unidades: number;
  receita: number;
  acos: number | null;
  acos_equilibrio: number | null;
  acos_alvo: number | null;
  situacao: SituacaoAds;
  parou_de_vender: boolean;
};

export type CampanhaAds = {
  campanha_id: string;
  nome: string;
  status: string | null;
  orcamento: number | null;
  acos_alvo: number | null;
  estrategia: string | null;
  gasto: number;
  cliques: number;
  unidades: number;
  receita: number;
  acos: number | null;
  anuncios: number;
  dias_no_limite: number;
  gasto_ultimo_dia: number | null;
  estourando: boolean;
};

export type VariacaoAds = {
  item_id: string;
  sku: string;
  nome: string | null;
  variacao: string | null;
  gasto: number;
  estimado: boolean;
  receita: number;
  unidades: number;
  tacos: number | null;
  acos_equilibrio: number | null;
};

type ItemAlerta = { item_id: string; titulo: string | null; gasto?: number; acos?: number | null; acos_equilibrio?: number | null };
export type AlertaAds =
  | { tipo: "orcamento"; nivel: string; campanha_id: string; nome: string; orcamento: number; gasto_ultimo_dia: number; dias_no_limite: number }
  | { tipo: "acos_alto"; nivel: string; quantidade: number; itens: ItemAlerta[] }
  | { tipo: "sem_vendas"; nivel: string; quantidade: number; gasto: number; itens: ItemAlerta[] }
  | { tipo: "parou_de_vender"; nivel: string; quantidade: number; dias: number; itens: ItemAlerta[] };

export type ProdutoAds = {
  sku: string;
  nome: string | null;
  foto: string | null;
  anuncios: string[];
  gasto: number;
  estimado: boolean;
  unidades: number;
  receita: number;
  tacos: number | null;
  lucro: number | null;
  margem: number | null;
  acos_equilibrio: number | null;
};

export type PainelAds = {
  periodo: { inicio: string; fim: string };
  integracao: { configurado: boolean; conectado: boolean; ultima_busca: string | null };
  cobertura: { inicio: string; fim: string } | null;
  skus: { sku: string; nome: string | null }[];
  tem_dados: boolean;
  cartoes: {
    gasto: number;
    acos: number | null;
    roas: number | null;
    tacos: number | null;
    receita_total: number;
    receita_ads: number | null;
    unidades_ads?: number;
    cliques?: number;
    impressoes?: number;
    gasto_manual?: number;
    fonte: "ml" | "manual";
  };
  alertas: AlertaAds[];
  origem: { unidades_ads: number; unidades_organicas: number; unidades_total: number; receita_ads: number; receita_organica: number } | null;
  campanhas: CampanhaAds[];
  anuncios: AnuncioAds[];
  variacoes: VariacaoAds[];
  produtos?: ProdutoAds[];
  variacoes_estimadas?: boolean;
};

export type LinhaVenda = {
  data: string;
  venda: string;
  pacote: string | null;
  sku: string;
  nome: string | null;
  foto: string | null;
  unidades: number;
  estado: string | null;
  situacao: "ok" | "cancelada" | "sem_custo";
  receita: number;
  tarifa: number;
  frete: number;
  ajustes: number;
  liquido: number;
  custo: number | null;
  imposto: number;
  lucro: number | null;
  origem: "excel" | "api";
};

export type Vendas = {
  vazio: boolean;
  filtro?: string;
  contagem?: { todas: number; efetivas: number; canceladas: number; sem_custo: number };
  resumo: { linhas?: number; pedidos?: number; unidades?: number; receita?: number; liquido?: number; lucro?: number; sem_custo?: number; api?: number };
  cortado?: boolean;
  linhas: LinhaVenda[];
};

export type LinhaCancelada = {
  data: string;
  venda: string;
  pacote: string | null;
  sku: string;
  nome: string | null;
  foto: string | null;
  unidades: number;
  categoria: string;
  motivo: string;
  motivo_planilha: string | null;
  detalhado_ml: boolean;
  valor_venda: number;
  reembolsado: number;
  perdido: number;
  resultado: number;
  origem: "excel" | "api";
};

export type Canceladas = {
  vazio: boolean;
  resumo: { linhas?: number; pedidos?: number; unidades?: number; valor_venda?: number; reembolsado?: number; perdido?: number; taxa?: number | null; api?: number };
  motivos: { categoria: string; motivo: string; quantidade: number; reembolsado: number; perdido: number }[];
  categorias: { categoria: string; quantidade: number }[];
  pendentes_ml?: number;
  cortado?: boolean;
  linhas: LinhaCancelada[];
};

export type Importacao = {
  gravado: boolean;
  linhas: number;
  pedidos: number;
  em_pacotes: number;
  canceladas: number;
  inicio: string;
  fim: string;
  novas: number;
  atualizadas: number;
  receita: number;
  skus_novos: string[];
};

export type ContaML = { id: number; apelido: string };

export type Integracoes = {
  mercado_livre: {
    configurado: boolean;
    conectado: boolean;
    conta: ContaML | null;
    redirect_uri: string | null;
    ultima_busca: string | null;
    ultimo_resultado: string | null;
  };
};

export type ResultadoBusca = { pedidos: number; novas: number; canceladas: number; sem_frete: number };
