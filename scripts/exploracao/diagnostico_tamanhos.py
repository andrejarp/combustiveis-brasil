import sys
sys.path.insert(0, "src")

from transform.clean import ler_arquivo_bruto, limpar_dataframe

CAMINHO = "data/raw/2025/2025-01-gasolina_etanol.csv"

df = limpar_dataframe(ler_arquivo_bruto(CAMINHO))

colunas_120 = ["municipio", "bairro", "complemento"]
for col in colunas_120:
    tamanhos = df[col].fillna("").str.len()
    idx_max = tamanhos.idxmax()
    print(f"\nColuna: {col}")
    print(f"  Tamanho máximo: {tamanhos.max()}")
    print(f"  Quantidade de linhas > 120 chars: {(tamanhos > 120).sum()}")
    if tamanhos.max() > 120:
        print(f"  Exemplo do valor mais longo: {df.loc[idx_max, col]!r}")
