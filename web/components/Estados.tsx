"use client";
import { useEffect, useState } from "react";

export function Carregando({ altura = 120 }: { altura?: number }) {
  return <div className="esqueleto" style={{ height: altura }} aria-busy="true" aria-label="Carregando" />;
}

export function Erro({ mensagem, tentar }: { mensagem: string; tentar?: () => void }) {
  return (
    <div className="erro" role="alert">
      {mensagem}{" "}
      {tentar ? <button type="button" className="sair" style={{ fontSize: 14 }} onClick={tentar}>Tentar de novo</button> : null}
    </div>
  );
}

export function Foto({ url, sku, tam = 38 }: { url?: string | null; sku: string; tam?: number }) {
  const [falhou, setFalhou] = useState(false);
  if (url && !falhou) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img className="foto" src={url} alt="" width={tam} height={tam} style={{ width: tam, height: tam }} loading="lazy" onError={() => setFalhou(true)} />;
  }
  return <div className="foto" style={{ width: tam, height: tam }} aria-hidden="true">{sku.slice(0, 2).toUpperCase()}</div>;
}

/** Carrega dados da API quando as dependências mudam; devolve [dados, erro, carregando, recarregar]. */
export function useDados<T>(buscar: () => Promise<T>, deps: unknown[]): [T | null, string | null, boolean, () => void] {
  const [dados, setDados] = useState<T | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [vez, setVez] = useState(0);
  useEffect(() => {
    let vivo = true;
    setCarregando(true);
    setErro(null);
    buscar()
      .then((d) => vivo && setDados(d))
      .catch((e: Error) => vivo && setErro(e.message || "Erro ao carregar."))
      .finally(() => vivo && setCarregando(false));
    return () => {
      vivo = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, vez]);
  return [dados, erro, carregando, () => setVez((x) => x + 1)];
}
