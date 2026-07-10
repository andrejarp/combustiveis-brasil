-- Migração: alarga campos de endereço livre para TEXT.
-- Motivo: campo 'complemento' de jan/2025 tinha valor de 128 chars
-- (resíduo de sistema legado de largura fixa), estourando o VARCHAR(120).
-- ALTER TYPE para TEXT é seguro e não perde dado já carregado.

ALTER TABLE anp.dim_posto ALTER COLUMN nome_rua TYPE TEXT;
ALTER TABLE anp.dim_posto ALTER COLUMN complemento TYPE TEXT;
ALTER TABLE anp.dim_posto ALTER COLUMN bairro TYPE TEXT;
