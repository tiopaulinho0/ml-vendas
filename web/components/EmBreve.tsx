import { PAINEL_ANTIGO } from "@/lib/api";

/** Tela que ainda não foi migrada: explica e leva ao painel atual. */
export default function EmBreve({ titulo, texto }: { titulo: string; texto: string }) {
  return (
    <>
      <header className="topo"><div><h1>{titulo}</h1><div className="sub">{texto}</div></div></header>
      <div className="cartao" style={{ display: "flex", flexDirection: "column", gap: 12, maxWidth: 620 }}>
        <h2>Esta tela chega na próxima etapa</h2>
        <div style={{ fontSize: 14, color: "var(--texto-2)", lineHeight: 1.5 }}>
          Enquanto isso, ela continua funcionando no painel atual, com os mesmos dados: o que você cadastrar lá aparece aqui.
        </div>
        {PAINEL_ANTIGO ? (
          <a className="botao" href={PAINEL_ANTIGO} target="_blank" rel="noopener noreferrer" style={{ alignSelf: "flex-start", display: "inline-flex", alignItems: "center" }}>
            Abrir no painel atual
          </a>
        ) : null}
      </div>
    </>
  );
}
