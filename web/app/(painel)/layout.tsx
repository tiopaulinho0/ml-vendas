"use client";
import { useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import Menu from "@/components/Menu";
import { api, lerSessao, type Eu } from "@/lib/api";
import { PeriodoProvider } from "@/lib/periodo";
import { PrivacidadeProvider } from "@/lib/privacidade";

/** Área logada: confere a sessão, desenha o menu e compartilha o período entre as telas. */
export default function LayoutPainel({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [pronto, setPronto] = useState(false);
  const [eu, setEu] = useState<Eu | null>(null);
  const [semCusto, setSemCusto] = useState<number>(0);

  useEffect(() => {
    if (!lerSessao()) {
      router.replace("/login");
      return;
    }
    setPronto(true);
    const carregar = () => {
      api.eu().then(setEu).catch(() => {});
      api.custos().then((c) => setSemCusto(c.sem_custo.length)).catch(() => {});
    };
    carregar();
    window.addEventListener("duo:mudou", carregar);
    return () => window.removeEventListener("duo:mudou", carregar);
  }, [router]);

  if (!pronto) return null;
  return (
    <PeriodoProvider>
      <PrivacidadeProvider>
        <div className="casca">
          <Menu eu={eu} semCusto={semCusto} />
          <main className="conteudo">
            <div className="miolo">{children}</div>
          </main>
        </div>
      </PrivacidadeProvider>
    </PeriodoProvider>
  );
}
