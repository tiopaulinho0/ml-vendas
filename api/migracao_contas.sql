-- Separação dos dados por conta (preparação para o painel atender várias empresas).
--
-- ⚠️ NÃO RODAR ANTES DA TROCA PARA O PAINEL NOVO.
-- Depois deste script, as chaves únicas passam a incluir conta_id, e o código atual
-- (Streamlit e buscar_vendas.py), que grava com ON CONFLICT(venda, sku), para de funcionar.
-- Ele é aplicado no dia da troca, junto com a versão do código que já usa conta_id.
--
-- Pode rodar mais de uma vez sem estragar nada (cada passo confere se já foi feito).
-- Todos os dados que já existem ficam na conta 1 (DUO Utilidades).

BEGIN;

CREATE TABLE IF NOT EXISTS contas (
    id BIGSERIAL PRIMARY KEY,
    nome TEXT NOT NULL,
    criado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO contas (id, nome) VALUES (1, 'DUO Utilidades') ON CONFLICT (id) DO NOTHING;
SELECT setval(pg_get_serial_sequence('contas', 'id'), GREATEST((SELECT MAX(id) FROM contas), 1));

CREATE TABLE IF NOT EXISTS usuarios (
    id BIGSERIAL PRIMARY KEY,
    conta_id BIGINT NOT NULL REFERENCES contas(id),
    email TEXT NOT NULL UNIQUE,
    nome TEXT,
    senha_hash TEXT NOT NULL,            -- nunca a senha em si
    papel TEXT NOT NULL DEFAULT 'dono',  -- dono | editor | leitura
    criado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE vendas      ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE custos      ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE publicidade ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE impostos    ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);
ALTER TABLE config      ADD COLUMN IF NOT EXISTS conta_id BIGINT NOT NULL DEFAULT 1 REFERENCES contas(id);

-- chaves únicas passam a valer dentro de cada conta
DO $$
BEGIN
    ALTER TABLE vendas DROP CONSTRAINT IF EXISTS vendas_venda_sku_key;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'vendas_conta_venda_sku_key') THEN
        ALTER TABLE vendas ADD CONSTRAINT vendas_conta_venda_sku_key UNIQUE (conta_id, venda, sku);
    END IF;

    ALTER TABLE custos DROP CONSTRAINT IF EXISTS custos_sku_vigencia_inicio_key;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'custos_conta_sku_vigencia_key') THEN
        ALTER TABLE custos ADD CONSTRAINT custos_conta_sku_vigencia_key UNIQUE (conta_id, sku, vigencia_inicio);
    END IF;

    ALTER TABLE publicidade DROP CONSTRAINT IF EXISTS publicidade_mes_sku_key;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'publicidade_conta_mes_sku_key') THEN
        ALTER TABLE publicidade ADD CONSTRAINT publicidade_conta_mes_sku_key UNIQUE (conta_id, mes, sku);
    END IF;

    ALTER TABLE impostos DROP CONSTRAINT IF EXISTS impostos_vigencia_inicio_key;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'impostos_conta_vigencia_key') THEN
        ALTER TABLE impostos ADD CONSTRAINT impostos_conta_vigencia_key UNIQUE (conta_id, vigencia_inicio);
    END IF;

    -- config: a chave passa a ser (conta, chave)
    IF EXISTS (SELECT 1 FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
               WHERE t.relname = 'config' AND c.contype = 'p' AND array_length(c.conkey, 1) = 1) THEN
        ALTER TABLE config DROP CONSTRAINT config_pkey;
        ALTER TABLE config ADD CONSTRAINT config_pkey PRIMARY KEY (conta_id, chave);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS vendas_conta_data_idx ON vendas (conta_id, data);
CREATE INDEX IF NOT EXISTS custos_conta_sku_idx ON custos (conta_id, sku);

COMMIT;
