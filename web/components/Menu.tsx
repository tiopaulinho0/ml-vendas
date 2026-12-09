"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { sair, type Eu } from "@/lib/api";
import { textoAtualizado } from "@/lib/formato";
import { IconeCaixas, IconeCalculadora, IconeCancelada, IconeLink, IconeLista, IconeMarca, IconeMoeda, IconeTrofeu, IconeVisao } from "./Icones";

const ITENS = [
  { href: "/", nome: "Visão geral", Icone: IconeVisao },
  { href: "/produtos", nome: "Produtos", Icone: IconeTrofeu },
  { href: "/calculadora", nome: "Calculadora de preço", curto: "Preço", Icone: IconeCalculadora },
  { href: "/custos", nome: "Custos e impostos", curto: "Custos", Icone: IconeMoeda },
  { href: "/vendas", nome: "Vendas", Icone: IconeLista },
  { href: "/canceladas", nome: "Cancelamentos", Icone: IconeCancelada },
  { href: "/integracoes", nome: "Integrações", Icone: IconeLink },
];

export default function Menu({ eu, semCusto }: { eu: Eu | null; semCusto?: number }) {
  const rota = usePathname();
  const atualizado = textoAtualizado(eu?.atualizado);
  return (
    <nav className="menu" aria-label="Menu principal">
      <div className="marca">
        <div className="marca-ico"><IconeMarca tam={20} /></div>
        <div><b>DUO Utilidades</b><small>Painel de vendas</small></div>
      </div>
      {ITENS.map(({ href, nome, curto, Icone }) => {
        const ativo = href === "/" ? rota === "/" : rota?.startsWith(href);
        return (
          <Link key={href} href={href} className={`item${ativo ? " ativo" : ""}`} aria-current={ativo ? "page" : undefined}>
            <Icone cor={ativo ? "#111" : "currentColor"} />
            {curto ? (<><span className="rotulo-longo">{nome}</span><span className="rotulo-curto" hidden>{curto}</span></>) : nome}
            {href === "/custos" && semCusto ? <span className="selo" title={`${semCusto} produto(s) sem custo`}>{semCusto}</span> : null}
          </Link>
        );
      })}
      <a href="/estoque" className="item">
        <IconeCaixas cor="currentColor" />
        <span className="rotulo-longo">Estoque pixel</span><span className="rotulo-curto" hidden>Estoque</span>
      </a>
      <div className="menu-rodape">
        <div><span className={`ponto${eu?.mercado_livre ? "" : " off"}`} />{eu?.mercado_livre ? "Mercado Livre conectado" : "Mercado Livre não conectado"}</div>
        {atualizado ? <div>{atualizado}</div> : null}
        <div>{eu?.usuario} · <button type="button" className="sair" onClick={sair}>Sair</button></div>
      </div>
    </nav>
  );
}
