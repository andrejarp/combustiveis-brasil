# Preços de Combustíveis no Brasil — Pipeline de Dados, Análises e Machine Learning

Projeto de portfólio de dados de ponta a ponta: ingestão de dados públicos da ANP e do IBGE, pipeline de limpeza e carga em PostgreSQL, 12 análises exploratórias, 2 modelos de machine learning e um dashboard executivo em Power BI.

**Período coberto:** janeiro/2023 a novembro/2026 (~3,33 milhões de registros de preço).
**Fontes:** [Série Histórica de Preços de Combustíveis (ANP)](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis) e [IPCA (IBGE, API SIDRA)](https://sidra.ibge.gov.br/).

---

## Stack

Python · PostgreSQL · pandas · psycopg2 · scikit-learn · Jupyter Notebook · Power BI Desktop

## Arquitetura do pipeline

```
ANP (CSV mensal)  ──┐
                     ├──► limpeza/normalização ──► PostgreSQL (schema estrela) ──┬──► 14 notebooks (análise + ML)
IBGE/IPCA (API)  ────┘                                                            └──► tabelas resultado_* ──► Power BI
```

- **Ingestão** (`src/ingestion/`): baixa arquivos mensais da ANP e a série do IPCA via API do IBGE.
- **Limpeza** (`src/transform/clean.py`): normaliza decimal com vírgula, encoding, categorias de produto, endereços incompletos — cada regra documentada com o caso real que a motivou.
- **Carga** (`src/load/loader.py`): upsert idempotente em modelo dimensional (fato + dimensões) no PostgreSQL.
- **Análise** (`notebooks/`): 14 notebooks, cada um validado com dado real antes de ser considerado concluído.
- **Dashboard**: Power BI conectado direto ao Postgres, com 6 páginas (Visão Geral, Geografia, Concorrência, Anomalias & Previsão, Mercado, Dinâmica), e um [painel web interativo](https://andrejarp.github.io/combustiveis-brasil/docs/painel/).
- **Atualização**: `scripts/atualizar_projeto.py` automatiza baixar dado novo, recarregar o banco e reexportar os resultados — um comando por mês.

## Estrutura do repositório

```
├── sql/                  # schema do banco + migrações
├── src/
│   ├── ingestion/        # download ANP + IPCA
│   ├── transform/        # limpeza e normalização
│   ├── load/             # carga no Postgres
│   └── analysis/         # funções reutilizáveis pelos notebooks
├── notebooks/            # as 14 análises, numeradas em ordem de execução
├── scripts/
│   ├── pipeline_mensal.py       # orquestra ingestão de meses novos
│   ├── atualizar_projeto.py     # pipeline de atualização completo, 1 comando
│   └── exploracao/              # scripts pontuais de investigação (histórico, não produção)
├── tests/                # testes unitários da camada de limpeza
└── HANDOFF.md            # estado técnico detalhado do projeto
```

## Como rodar

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# banco de dados
# (crie o banco `anp_combustiveis` no pgAdmin, depois rode em ordem:)
# sql/schema.sql → sql/migracao_001_texto_livre.sql → sql/migracao_002_bandeira_uf_invalida.sql → sql/schema_resultados.sql

cp .env.example .env   # preencha suas credenciais do Postgres

# carga inicial completa (demora — baixa 3+ anos de dado)
python scripts\pipeline_mensal.py
python src\ingestion\ingest_ipca.py

# análises
jupyter notebook notebooks/

# atualização mensal (depois da carga inicial)
python scripts\atualizar_projeto.py
```

## Principais achados

- **Inflação**: gasolina subiu **28,8%** no período (contra **19,5%** do IPCA geral) — validado de forma independente contra o IPCA oficial do IBGE (subitem gasolina: 30,6%), com divergência de só 1,8 ponto percentual entre as duas metodologias.
- **Paridade etanol/gasolina**: compensa etanol de forma consistente só no cinturão de cana (MT, SP, MS, PR, GO, MG) — em quase todo o resto do país, nunca compensa.
- **Concentração de mercado (HHI)**: a maioria dos municípios é competitiva, mas casos como Contagem/MG (80 postos, só 10 marcas distintas, HHI ~2.978) mostram concentração real mesmo em cidades grandes.
- **Difusão de preço**: aumentos se propagam mais rápido e mais completamente entre postos do que quedas — evidência de rigidez assimétrica de preço.
- **Comportamento atípico**: uma rede específica ("Duque", região de Alphaville/Barueri-SP) aparece de forma consistente tanto como persistentemente cara (análise de outlier) quanto como mais volátil (análise de volatilidade) — dois métodos independentes convergindo no mesmo achado.
- **Clustering de municípios**: 3 perfis de mercado identificados (concentrado-e-caro / competitivo-e-barato / instável), mas com separação estatística fraca (silhouette ~0,21) — reportado com essa ressalva, não vendido como categorização definitiva.
- **Previsão de preço**: com a série atualizada até nov/2026, o modelo de gradient boosting **não** bate a baseline ingênua (MAE 0,0126 vs. 0,0109, ~16% pior) — no horizonte de 1 semana, o preço de hoje já é o melhor preditor do preço da semana seguinte, consistente com a dificuldade conhecida de prever preço de commodity em horizonte curto.

## Limitações conhecidas

- Abril/2026 foi publicado pela ANP em `.xlsx` em vez de `.csv` e precisou de carga manual (documentado em `scripts/exploracao/`).
- O clustering de municípios tem separação estatística fraca entre 2 dos 3 grupos — tratado como estrutura contínua, não categorias rígidas.
- "Competição vs. preço" usa número absoluto de postos, sem normalizar por população — uma extensão futura natural seria trazer dado populacional do IBGE.
- A análise de sazonalidade mensal foi inconclusiva (só 3 anos completos de dado, com 2025 quebrando o padrão dos 2 anos anteriores) — reportado honestamente como tal, não forçado.

## Painel interativo

**[Abrir o painel interativo](https://andrejarp.github.io/combustiveis-brasil/docs/painel/)** — versão web do dashboard (HTML estático gerado por `scripts/gerar_painel_html.py`, com os dados embutidos), atualizada a cada execução de `scripts/atualizar_projeto.py`. Detalhes na seção [Painel HTML](#painel-html-docspainel).

## Dashboard Power BI

6 páginas conectadas direto ao PostgreSQL, cada uma resumindo um grupo de análises do Jupyter. Prints atualizados em 30/12/2026 (dados até nov/2026).

**Página 1 — Visão Geral:** KPIs (preço atual, variação mensal, inflação acumulada) e evolução do preço nacional vs. IPCA.

![Visão Geral](docs/imagens/powerbi_pagina1_visao_geral.png)

**Página 2 — Geografia:** preço médio por estado, ranking de bandeiras, paridade etanol/gasolina por estado.

![Geografia](docs/imagens/powerbi_pagina2_geografia.png)

**Página 3 — Concorrência:** distribuição do HHI, competição vs. preço, clusters de município.

![Concorrência](docs/imagens/powerbi_pagina3_concorrencia.png)

**Página 4 — Anomalias & Previsão:** postos com preço atípico, postos mais voláteis, previsão de preço vs. real.

![Anomalias e Previsão](docs/imagens/powerbi_pagina4_anomalias_previsao.png)

**Página 5 — Mercado:** prêmio de preço por bandeira, efeito da concentração (HHI) no preço, dispersão de preço e cobertura da coleta.

![Mercado](docs/imagens/powerbi_pagina5_mercado.png)

**Página 6 — Dinâmica:** choques semanais, paridade etanol/gasolina ao longo do tempo, correlação ANP × IPCA e previsão vs. baseline.

![Dinâmica](docs/imagens/powerbi_pagina6_dinamica.png)

> O arquivo `.pbix` não está incluído no repositório — ele depende de uma conexão ativa com o PostgreSQL local, então não funcionaria fora da máquina onde foi construído. As imagens acima refletem o dashboard funcionando com o banco completo.

## Licença dos dados

Dados públicos da ANP e do IBGE, sob suas respectivas políticas de dados abertos do governo brasileiro.

## Painel HTML (docs/painel)

Além do Power BI, o pipeline gera um painel web estático, atualizado como **etapa 5/5** do `scripts/atualizar_projeto.py` (a 4/5 roda `analises_avancadas.py`).

- `scripts/gerar_painel_html.py` consulta o PostgreSQL, grava `docs/painel/dados.json` e renderiza `docs/painel/index.html` a partir de `scripts/painel_template.html` (os dados são embutidos no HTML, então o arquivo abre direto no navegador).
- Rodar isolado: `python scripts/gerar_painel_html.py`. Reaplicar só o template sem banco: `python scripts/gerar_painel_html.py --so-html`.
- Deve rodar **depois** dos notebooks da etapa 3: inflação, KPIs, HHI, clusters, atípicos, volatilidade, previsão e paridade vêm das tabelas `anp.resultado_*`. Preços mensais, mapa por UF e por bandeira são calculados direto de `fact_preco`.
- Se algum notebook falhar, a etapa 4 é pulada (o painel leria resultados defasados).

Limitações conhecidas:
- Os nomes dos 3 perfis de município ("Mercados maduros", "Pequenos e concentrados", "Instáveis") são uma regra sobre as médias do cluster (função `nomear_clusters`), não saída do modelo. Se o k-means mudar de k ou de perfil, revise.
- Municípios, postos e bandeiras vêm sem acento e em maiúsculas do banco; `bonito()` corrige só um conjunto pequeno de palavras.
- O preço "atual" do painel é a média do **último mês da série**, que pode estar incompleto.
- Na primeira execução, `validar()` compara 36 pontos históricos (2023) com os valores do modelo Power BI; divergência indica erro no SQL.

### Análises avançadas (scripts/analises_avancadas.py)

Requer `pip install statsmodels scipy`. Lê preços posto-semana do Postgres, grava `docs/painel/analises.json` e o painel as exibe em 3 abas (Séries e previsão, Dinâmica de preços, Regiões e etanol).

Análises: índice a posto constante (corrige viés de composição da amostra), STL e choques, rigidez e assimetria de preço, convergência (σ e β) entre UFs, difusão/lead-lag entre UFs, etanol (meia-vida e cointegração), share de bandeiras, previsão ARIMA com backtest móvel.

Status de validação: a lógica foi testada só com dados sintéticos; o SQL e os resultados reais ainda precisam ser conferidos na primeira execução. Cada análise falha de forma isolada (erro vai para `analises.json["erros"]`). Limites: sem custo de aquisição não há teste completo de "rockets and feathers"; convergência sem controle de ICMS; share de bandeira é de postos na amostra, não de volume.
