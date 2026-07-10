-- =============================================================
-- Tabelas de resultado consolidado -- gravam a saída de análises
-- que só existiam em Python (HHI, clustering, atípicos, previsão),
-- pra servir de fonte de dado pro Power BI.
--
-- Estratégia: TRUNCATE + INSERT a cada execução (são "fotos"
-- do resultado mais recente, não histórico incremental).
-- =============================================================

CREATE TABLE IF NOT EXISTS anp.resultado_hhi_municipio (
    municipio       VARCHAR(120) NOT NULL,
    estado_sigla    CHAR(2) NOT NULL,
    n_postos        INTEGER,
    n_concorrentes_distintos INTEGER,
    hhi             NUMERIC(10,2),
    classificacao   VARCHAR(40),
    PRIMARY KEY (municipio, estado_sigla)
);

CREATE TABLE IF NOT EXISTS anp.resultado_cluster_municipio (
    municipio       VARCHAR(120) NOT NULL,
    estado_sigla    CHAR(2) NOT NULL,
    regiao_sigla    VARCHAR(10),
    cluster         INTEGER,
    preco_medio     NUMERIC(6,3),
    n_postos        INTEGER,
    hhi             NUMERIC(10,2),
    dispersao_cv    NUMERIC(8,4),
    volatilidade_temporal NUMERIC(8,4),
    PRIMARY KEY (municipio, estado_sigla)
);

-- Adiciona colunas PCA (pc1/pc2) se a tabela já existia sem elas
ALTER TABLE anp.resultado_cluster_municipio ADD COLUMN IF NOT EXISTS pc1 NUMERIC(10,4);
ALTER TABLE anp.resultado_cluster_municipio ADD COLUMN IF NOT EXISTS pc2 NUMERIC(10,4);

CREATE TABLE IF NOT EXISTS anp.resultado_posto_atipico (
    cnpj            VARCHAR(20) NOT NULL,
    revenda         VARCHAR(200),
    bandeira        VARCHAR(80),
    municipio       VARCHAR(120),
    estado_sigla    CHAR(2),
    n_semanas       INTEGER,
    desvio_medio    NUMERIC(8,4),
    classificacao   VARCHAR(40),  -- 'PERSISTENTEMENTE_CARO' / 'PERSISTENTEMENTE_BARATO'
    PRIMARY KEY (cnpj, estado_sigla)
);

CREATE TABLE IF NOT EXISTS anp.resultado_volatilidade_posto (
    cnpj            VARCHAR(20) NOT NULL,
    revenda         VARCHAR(200),
    bandeira        VARCHAR(80),
    municipio       VARCHAR(120),
    estado_sigla    CHAR(2),
    n_transicoes    INTEGER,
    volatilidade_residual NUMERIC(8,5),
    PRIMARY KEY (cnpj, estado_sigla)
);

CREATE TABLE IF NOT EXISTS anp.resultado_previsao (
    ano             SMALLINT,
    semana_iso      SMALLINT,
    preco_real      NUMERIC(6,3),
    preco_previsto_modelo NUMERIC(6,3),
    preco_previsto_baseline NUMERIC(6,3),
    PRIMARY KEY (ano, semana_iso)
);

CREATE TABLE IF NOT EXISTS anp.resultado_paridade_estado (
    estado_sigla    CHAR(2) PRIMARY KEY,
    n_semanas       INTEGER,
    razao_media     NUMERIC(6,4),
    pct_semanas_compensa_etanol NUMERIC(6,4)
);

CREATE TABLE IF NOT EXISTS anp.resultado_kpis_gerais (
    id                          SERIAL PRIMARY KEY,
    preco_medio_atual           NUMERIC(6,3),
    variacao_mensal_pct         NUMERIC(6,3),
    inflacao_acumulada_anp      NUMERIC(6,2),
    inflacao_acumulada_ipca_gasolina NUMERIC(6,2),
    inflacao_acumulada_ipca_geral NUMERIC(6,2),
    atualizado_em               TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS anp.resultado_serie_inflacao (
    ano                     SMALLINT,
    mes                     SMALLINT,
    periodo                 VARCHAR(7),
    indice_anp              NUMERIC(8,3),
    indice_ipca_gasolina    NUMERIC(8,3),
    indice_ipca_geral       NUMERIC(8,3),
    PRIMARY KEY (ano, mes)
);
