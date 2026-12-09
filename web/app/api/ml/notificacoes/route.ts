// Avisos (webhooks) do Mercado Livre para o Estoque Pixel.
//
// O ML exige resposta 200 em poucos milissegundos, e o servidor no Render (plano grátis) pode estar
// dormindo. Por isso este endereço, que roda na Vercel e responde na hora, só grava o aviso na fila
// (tabela ml_notificacoes do mesmo banco Neon) e, depois de responder, acorda o servidor para processar.
// O aviso não traz os dados: o servidor sempre consulta o recurso no ML com o token da conta.
//
// Variáveis na Vercel (Settings → Environment Variables), nenhuma com NEXT_PUBLIC:
//   DATABASE_URL   o mesmo banco do Render (Neon)
//   ML_APP_ID      id da aplicação no DevCenter (avisos de outra aplicação são ignorados)
//   FILA_SEGREDO   o mesmo valor configurado no Render
import { after } from "next/server";
import { neon } from "@neondatabase/serverless";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 60;

const TOPICOS = new Set(["orders_v2", "orders", "questions", "items", "shipments", "fbm_stock_operations"]);
const API = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");

type Aviso = { topic?: string; resource?: string; user_id?: number | string; application_id?: number | string };

function acordarServidor(corpoSeSemBanco?: Aviso) {
  after(async () => {
    if (!API) return;
    try {
      if (corpoSeSemBanco) {
        // sem DATABASE_URL na Vercel: entrega o aviso direto ao servidor
        await fetch(`${API}/api/ml/notificacoes`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(corpoSeSemBanco),
          signal: AbortSignal.timeout(55000),
        });
      }
      if (process.env.FILA_SEGREDO) {
        await fetch(`${API}/api/estoque/fila`, {
          method: "POST",
          headers: { "X-Fila-Segredo": process.env.FILA_SEGREDO },
          signal: AbortSignal.timeout(55000),
        });
      }
    } catch {
      // o servidor processa a fila na próxima vez que alguém abrir o Estoque Pixel
    }
  });
}

export async function POST(req: Request) {
  let corpo: Aviso;
  try {
    corpo = (await req.json()) as Aviso;
  } catch {
    return Response.json({ ok: false });
  }
  const app = (process.env.ML_APP_ID || "").trim();
  const topico = String(corpo.topic || "");
  // responde 200 mesmo quando ignora, para o ML não reenviar
  if (!app || String(corpo.application_id) !== app || !TOPICOS.has(topico)) {
    return Response.json({ ok: true, ignorado: true });
  }
  const url = process.env.DATABASE_URL;
  if (!url) {
    acordarServidor(corpo);
    return Response.json({ ok: true });
  }
  const recurso = String(corpo.resource || "").slice(0, 300);
  const usuario = String(corpo.user_id || "");
  const agora = new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  try {
    const sql = neon(url);
    await sql`INSERT INTO ml_notificacoes (recebido_em, ml_user_id, topico, recurso) VALUES (${agora}, ${usuario}, ${topico}, ${recurso})`;
    acordarServidor();
  } catch {
    // tabela ainda não criada (servidor nunca subiu com a versão nova) ou banco fora: entrega direto
    acordarServidor(corpo);
  }
  return Response.json({ ok: true });
}

export function GET() {
  return Response.json({ ok: true, info: "Endereço de avisos do Mercado Livre para o Estoque Pixel." });
}
