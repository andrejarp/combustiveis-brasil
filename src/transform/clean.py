"""
Limpeza e normalização dos arquivos brutos da ANP.

Peculiaridades confirmadas no arquivo real (formato 2023+):
- separador ';'
- decimal com vírgula ('6,29')
- data no formato dd/mm/yyyy
- BOM (byte order mark) no início do arquivo -> exige encoding 'utf-8-sig'
- coluna 'Valor de Compra' quase sempre vazia
"""
from __future__ import annotations

import pandas as pd

# Mapeamento produto_raw (como vem no arquivo) -> categoria normalizada.
# GNV e GLP aparecem MISTURADOS no arquivo de diesel (confirmado em arquivo real) —
# são produtos conhecidos, só que fora do escopo deste projeto (gasolina+etanol+diesel).
# Por isso ganham a categoria sentinela FORA_DE_ESCOPO em vez de gerar erro:
# erro fica reservado para produto verdadeiramente desconhecido/inesperado.
FORA_DE_ESCOPO = "FORA_DE_ESCOPO"

CATEGORIA_MAP = {
    "GASOLINA": "GASOLINA",
    "GASOLINA ADITIVADA": "GASOLINA",
    "ETANOL": "ETANOL",
    "DIESEL": "DIESEL",
    "DIESEL S10": "DIESEL",
    "DIESEL S500": "DIESEL",
    "OLEO DIESEL": "DIESEL",
    "OLEO DIESEL S10": "DIESEL",
    "GNV": FORA_DE_ESCOPO,
    "GLP": FORA_DE_ESCOPO,
}

COLUNAS_ESPERADAS = [
    "Regiao - Sigla",
    "Estado - Sigla",
    "Municipio",
    "Revenda",
    "CNPJ da Revenda",
    "Nome da Rua",
    "Numero Rua",
    "Complemento",
    "Bairro",
    "Cep",
    "Produto",
    "Data da Coleta",
    "Valor de Venda",
    "Valor de Compra",
    "Unidade de Medida",
    "Bandeira",
]


def ler_arquivo_bruto(caminho: str) -> pd.DataFrame:
    """Lê o CSV bruto da ANP, já tratando encoding e separador."""
    df = pd.read_csv(
        caminho,
        sep=";",
        encoding="utf-8-sig",  # resolve o BOM
        dtype=str,             # lê tudo como string; conversão é feita depois, de forma explícita
    )
    faltando = set(COLUNAS_ESPERADAS) - set(df.columns)
    if faltando:
        raise ValueError(
            f"Schema mudou! Colunas esperadas ausentes: {faltando}. "
            "Isso indica que o formato do arquivo é diferente do validado — "
            "não prossiga sem investigar antes."
        )
    return df


def parse_decimal_br(serie: pd.Series) -> pd.Series:
    """Converte string '6,29' -> float 6.29. Vazio/NaN vira NaN, não zero."""
    return (
        serie.str.strip()
        .str.replace(".", "", regex=False)  # remove separador de milhar, se houver
        .str.replace(",", ".", regex=False)
        .replace("", pd.NA)
        .astype(float)
    )


def parse_data_br(serie: pd.Series) -> pd.Series:
    """Converte string 'dd/mm/yyyy' -> datetime. Formato explícito, sem inferência."""
    return pd.to_datetime(serie, format="%d/%m/%Y", errors="raise")


def normalizar_categoria(produto_raw) -> str:
    """Mapeia variantes de produto para categoria (GASOLINA/ETANOL/DIESEL).
    Levanta erro para produto desconhecido em vez de ignorar silenciosamente.
    Produto ausente (NaN) é tratado à parte, antes desta função ser chamada
    (ver limpar_dataframe) — aqui assumimos que produto_raw já é string."""
    if pd.isna(produto_raw):
        raise ValueError("normalizar_categoria recebeu NaN — filtre antes de chamar esta função.")
    chave = produto_raw.strip().upper()
    if chave not in CATEGORIA_MAP:
        raise ValueError(
            f"Produto '{produto_raw}' não mapeado em CATEGORIA_MAP. "
            "Adicione o mapeamento antes de prosseguir — não descarte a linha silenciosamente."
        )
    return CATEGORIA_MAP[chave]


def limpar_dataframe(df_bruto: pd.DataFrame) -> pd.DataFrame:
    """Aplica toda a limpeza e retorna um DataFrame tipado e pronto para carga."""
    df = df_bruto.copy()

    df["valor_venda"] = parse_decimal_br(df["Valor de Venda"])
    df["valor_compra"] = parse_decimal_br(df["Valor de Compra"])
    df["data_coleta"] = parse_data_br(df["Data da Coleta"])
    # Produto ausente (NaN) impede qualquer classificação -> descarta antes,
    # de forma explícita e contada. Confirmado em dado real (jan/2023 diesel_gnv).
    n_antes = len(df)
    df = df[df["Produto"].notna()]
    n_sem_produto = n_antes - len(df)
    if n_sem_produto:
        print(f"[limpar_dataframe] Descartadas {n_sem_produto} linhas sem Produto preenchido.")

    df["categoria_combustivel"] = df["Produto"].apply(normalizar_categoria)

    # numero_rua ausente (comum em endereço de rodovia, ex: "RODOVIA MG 30 KM 18")
    # vira NaN no pandas. NaN/NULL nunca é igual a si mesmo em Python nem em SQL,
    # o que quebra tanto o lookup em dicionário quanto a UNIQUE constraint do Postgres
    # (duas linhas com numero_rua NULL nunca conflitam, permitindo duplicata silenciosa).
    # Por isso usamos um sentinela explícito em vez de deixar nulo.
    df["Numero Rua"] = df["Numero Rua"].fillna("S/N").replace("", "S/N")

    # Descarta produtos fora de escopo (GNV, GLP), de forma explícita e contada
    n_antes = len(df)
    df = df[df["categoria_combustivel"] != FORA_DE_ESCOPO]
    n_fora_escopo = n_antes - len(df)
    if n_fora_escopo:
        print(f"[limpar_dataframe] Descartadas {n_fora_escopo} linhas fora de escopo (GNV/GLP).")

    # Linhas sem preço de venda não servem para nenhuma das 9 análises -> descarta,
    # mas de forma explícita e contada (não silenciosa)
    n_antes = len(df)
    df = df[df["valor_venda"].notna()]
    n_depois = len(df)
    if n_antes != n_depois:
        print(f"[limpar_dataframe] Descartadas {n_antes - n_depois} linhas sem valor_venda.")

    return df.rename(
        columns={
            "Regiao - Sigla": "regiao_sigla",
            "Estado - Sigla": "estado_sigla",
            "Municipio": "municipio",
            "Revenda": "revenda",
            "CNPJ da Revenda": "cnpj",
            "Nome da Rua": "nome_rua",
            "Numero Rua": "numero_rua",
            "Complemento": "complemento",
            "Bairro": "bairro",
            "Cep": "cep",
            "Produto": "produto_raw",
            "Unidade de Medida": "unidade_medida",
            "Bandeira": "bandeira",
        }
    )
