"""
Valida um arquivo real baixado da ANP passando pelo clean.py inteiro.
Roda ANTES de qualquer carga no Postgres — se algo quebrar aqui,
é mais barato descobrir agora do que no meio do load.
"""
import sys
sys.path.insert(0, "src")  # só para rodar como script solto; pytest usa pyproject.toml

from transform.clean import ler_arquivo_bruto, limpar_dataframe

CAMINHO = "data/raw/2024/2024-06-diesel_gnv.csv"

print(f"Lendo {CAMINHO}...")
df_bruto = ler_arquivo_bruto(CAMINHO)
print(f"Linhas brutas: {len(df_bruto):,}")
print(f"Produtos distintos encontrados: {sorted(df_bruto['Produto'].unique())}")

print("\nAplicando limpeza...")
df_limpo = limpar_dataframe(df_bruto)
print(f"\nLinhas após limpeza: {len(df_limpo):,}")
print(f"Categorias finais: {df_limpo['categoria_combustivel'].value_counts().to_dict()}")
print(f"\nAmostra:")
print(df_limpo[["municipio", "estado_sigla", "categoria_combustivel", "data_coleta", "valor_venda", "bandeira"]].head(10))

print(f"\nRange de datas: {df_limpo['data_coleta'].min()} a {df_limpo['data_coleta'].max()}")
print(f"Municípios distintos: {df_limpo['municipio'].nunique()}")
print(f"Postos distintos (CNPJ): {df_limpo['cnpj'].nunique()}")
