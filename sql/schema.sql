-- =============================================================
-- Schema: anp_combustiveis
-- Modelo dimensional (star schema) para preços de combustíveis
-- Fonte: ANP - Série Histórica de Preços de Combustíveis
-- =============================================================

CREATE SCHEMA IF NOT EXISTS anp;

-- -------------------------------------------------------------
-- DIMENSÕES
-- -------------------------------------------------------------

CREATE TABLE IF NOT EXISTS anp.dim_municipio (
    municipio_id    SERIAL PRIMARY KEY,
    municipio       VARCHAR(120) NOT NULL,
    estado_sigla    CHAR(2) NOT NULL,
    regiao_sigla    VARCHAR(10) NOT NULL,
    UNIQUE (municipio, estado_sigla)
);

CREATE TABLE IF NOT EXISTS anp.dim_posto (
    posto_id        SERIAL PRIMARY KEY,
    cnpj            VARCHAR(20) NOT NULL,
    revenda         VARCHAR(200),
    bandeira        VARCHAR(80),
    nome_rua        TEXT,
    numero_rua      VARCHAR(20),
    complemento     TEXT,
    bairro          TEXT,
    cep             VARCHAR(12),
    municipio_id    INTEGER REFERENCES anp.dim_municipio(municipio_id),
    UNIQUE (cnpj, nome_rua, numero_rua, municipio_id)
    -- UNIQUE composta porque o mesmo CNPJ de rede pode ter várias unidades físicas
);

CREATE TABLE IF NOT EXISTS anp.dim_combustivel (
    combustivel_id  SERIAL PRIMARY KEY,
    produto_raw     VARCHAR(60) NOT NULL UNIQUE,  -- valor exato como vem no arquivo ANP
    categoria       VARCHAR(30) NOT NULL           -- normalizado: GASOLINA / ETANOL / DIESEL
);

CREATE TABLE IF NOT EXISTS anp.dim_tempo (
    tempo_id        SERIAL PRIMARY KEY,
    data_coleta     DATE NOT NULL UNIQUE,
    ano             SMALLINT NOT NULL,
    mes             SMALLINT NOT NULL,
    semana_iso      SMALLINT NOT NULL
);

CREATE TABLE IF NOT EXISTS anp.dim_icms (
    icms_id         SERIAL PRIMARY KEY,
    estado_sigla    CHAR(2) NOT NULL,
    aliquota        NUMERIC(5,2) NOT NULL,
    vigencia_inicio DATE NOT NULL,
    vigencia_fim    DATE,  -- NULL = ainda vigente
    UNIQUE (estado_sigla, vigencia_inicio)
);

-- -------------------------------------------------------------
-- FATOS
-- -------------------------------------------------------------

CREATE TABLE IF NOT EXISTS anp.fact_preco (
    fact_id         BIGSERIAL PRIMARY KEY,
    posto_id        INTEGER NOT NULL REFERENCES anp.dim_posto(posto_id),
    tempo_id        INTEGER NOT NULL REFERENCES anp.dim_tempo(tempo_id),
    combustivel_id  INTEGER NOT NULL REFERENCES anp.dim_combustivel(combustivel_id),
    valor_venda     NUMERIC(6,3) NOT NULL,
    valor_compra    NUMERIC(6,3),  -- quase sempre NULL, mantido por completude
    unidade_medida  VARCHAR(20),
    UNIQUE (posto_id, tempo_id, combustivel_id)
    -- UNIQUE previne duplicidade se o mesmo arquivo for carregado 2x (idempotência)
);

CREATE INDEX IF NOT EXISTS idx_fact_preco_tempo ON anp.fact_preco(tempo_id);
CREATE INDEX IF NOT EXISTS idx_fact_preco_posto ON anp.fact_preco(posto_id);
CREATE INDEX IF NOT EXISTS idx_fact_preco_combustivel ON anp.fact_preco(combustivel_id);

CREATE TABLE IF NOT EXISTS anp.fact_ipca (
    fact_id         SERIAL PRIMARY KEY,
    ano             SMALLINT NOT NULL,
    mes             SMALLINT NOT NULL,
    subitem         VARCHAR(60) NOT NULL,  -- ex: 'Gasolina', 'Etanol', 'Óleo diesel', 'Geral'
    variacao_mensal NUMERIC(6,3),
    UNIQUE (ano, mes, subitem)
);
