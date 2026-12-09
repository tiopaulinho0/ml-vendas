// Endereço do servidor (API) para a página estática do Estoque Pixel (public/estoque/index.html).
export const dynamic = "force-static";

export function GET() {
  const api = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
  return new Response(`window.EP=${JSON.stringify({ api })};`, {
    headers: { "Content-Type": "application/javascript; charset=utf-8" },
  });
}
