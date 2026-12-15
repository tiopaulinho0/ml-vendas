"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { IconeRelogio } from "@/components/Icones";
import { api, type UltimaVenda } from "@/lib/api";
import { quandoBR, tempoDecorrido, textoAtualizado } from "@/lib/formato";

// A busca automática roda a cada 12 horas: até ~13h sem venda nova é normal; depois disso, atenção.
const ATENCAO_MIN = 13 * 60;
const ALTO_MIN = 24 * 60;

/** Indicador destacado: há quanto tempo a integração com o Mercado Livre não traz uma venda nova. */
export default function SemVendas() {
  const [d, setD] = useState<UltimaVenda | null>(null);
  const [buscadoEm, setBuscadoEm] = useState(0);
  const [, setTique] = useState(0);

  useEffect(() => {
    let vivo = true;
    const buscar = () =>
      api
        .ultimaVenda()
        .then((x) => {
          if (!vivo) return;
          setD(x);
          setBuscadoEm(Date.now());
        })
        .catch(() => {});
    buscar();
    const recarregar = setInterval(buscar, 10 * 60000);
    const relogio = setInterval(() => setTique((t) => t + 1), 30000); // o contador anda sozinho
    return () => {
      vivo = false;
      clearInterval(recarregar);
      clearInterval(relogio);
    };
  }, []);

  if (!d) return null;
  if (d.minutos === null)
    return (
      <section className="sem-vendas atencao" aria-label="Integração com o Mercado Livre">
        <span className="msg"><IconeRelogio cor="#8A6100" tam={15} /><span>Integração com o Mercado Livre: <span className="val">nenhuma venda registrada ainda</span></span></span>
        <span className="det"><Link className="link" href="/integracoes">Ver integração</Link></span>
      </section>
    );

  const minutos = d.minutos + Math.floor((Date.now() - buscadoEm) / 60000);
  const tom = minutos >= ALTO_MIN ? "alto" : minutos >= ATENCAO_MIN ? "atencao" : "ok";
  const cor = tom === "alto" ? "#C62828" : tom === "atencao" ? "#8A6100" : "#00873F";
  const busca = textoAtualizado(d.ultima_busca);
  return (
    <section className={`sem-vendas ${tom}`} aria-label="Integração com o Mercado Livre" role={tom === "alto" ? "alert" : undefined}>
      <span className="msg"><IconeRelogio cor={cor} tam={15} /><span>Sem integração com o Mercado Livre há <span className="val">{tempoDecorrido(minutos)}</span></span></span>
      <span className="det">
        Última venda: {quandoBR(d.ultima_venda, d.agora)}
        {busca ? <> · Última busca: {busca.replace("Atualizado ", "")}</> : null}
        {" · "}<Link className="link" href="/integracoes">{tom === "ok" ? "Integração" : "Conferir integração"}</Link>
      </span>
    </section>
  );
}
