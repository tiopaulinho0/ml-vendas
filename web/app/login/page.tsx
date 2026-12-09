"use client";
import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { API_URL, api, salvarSessao } from "@/lib/api";
import { IconeMarca } from "@/components/Icones";

export default function Login() {
  const router = useRouter();
  const [usuario, setUsuario] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  // acorda o servidor (plano grátis do Render dorme) enquanto a pessoa digita a senha
  useEffect(() => {
    fetch(`${API_URL}/api/saude`).catch(() => {});
  }, []);

  async function entrar(e: FormEvent) {
    e.preventDefault();
    setErro(null);
    setEnviando(true);
    try {
      salvarSessao(await api.login(usuario, senha));
      // ?volta=/estoque leva de volta para onde a pessoa estava (só caminhos deste site)
      const volta = new URLSearchParams(window.location.search).get("volta") || "/";
      if (volta.startsWith("/estoque")) window.location.href = volta;
      else router.replace(volta.startsWith("/") && !volta.startsWith("//") ? volta : "/");
    } catch (err) {
      setErro((err as Error).message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="login">
      <form className="cartao" onSubmit={entrar} style={{ padding: 28 }}>
        <div className="marca" style={{ padding: 0 }}>
          <div className="marca-ico"><IconeMarca tam={20} /></div>
          <div><b>DUO Utilidades</b><small>Painel de vendas</small></div>
        </div>
        <h1 style={{ fontSize: 22, fontWeight: 800 }}>Entrar</h1>
        <label className="campo">Usuário
          <input autoComplete="username" value={usuario} onChange={(e) => setUsuario(e.target.value)} required />
        </label>
        <label className="campo">Senha
          <input type="password" autoComplete="current-password" value={senha} onChange={(e) => setSenha(e.target.value)} required />
        </label>
        {erro ? <div className="erro" role="alert">{erro}</div> : null}
        <button className="botao" type="submit" disabled={enviando}>{enviando ? "Entrando…" : "Entrar"}</button>
      </form>
    </div>
  );
}
