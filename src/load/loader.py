"""
Carga dos dados limpos no Postgres via psycopg2 puro.

Estratégia: carregar dimensões primeiro (com ON CONFLICT DO NOTHING,
idempotente), montar mapas id, depois inserir fatos em lote com
execute_values (muito mais rápido que insert linha a linha para
dezenas de milhares de registros).

Rodar de novo o mesmo arquivo não duplica nada — as UNIQUE constraints
do schema.sql cuidam disso via ON CONFLICT.
"""
from __future__ import annotations

import os
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv
import pandas as pd

load_dotenv()


def conectar():
    return psycopg2.connect(
        host=os.getenv("PGHOST"),
        port=os.getenv("PGPORT"),
        dbname=os.getenv("PGDATABASE"),
        user=os.getenv("PGUSER"),
        password=os.getenv("PGPASSWORD"),
    )


def carregar_dim_municipio(conn, df: pd.DataFrame) -> dict:
    """Insere municípios distintos, retorna mapa (municipio, estado_sigla) -> municipio_id."""
    distintos = df[["municipio", "estado_sigla", "regiao_sigla"]].drop_duplicates()
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO anp.dim_municipio (municipio, estado_sigla, regiao_sigla)
            VALUES %s
            ON CONFLICT (municipio, estado_sigla) DO NOTHING
            """,
            distintos.values.tolist(),
        )
        conn.commit()
        cur.execute("SELECT municipio_id, municipio, estado_sigla FROM anp.dim_municipio")
        return {(row[1], row[2]): row[0] for row in cur.fetchall()}


def carregar_dim_posto(conn, df: pd.DataFrame, mapa_municipio: dict) -> dict:
    """Insere postos distintos, retorna mapa (cnpj, nome_rua, numero_rua, municipio_id) -> posto_id."""
    df = df.copy()
    df["municipio_id"] = df.apply(
        lambda r: mapa_municipio[(r["municipio"], r["estado_sigla"])], axis=1
    )
    distintos = df[
        ["cnpj", "revenda", "bandeira", "nome_rua", "numero_rua",
         "complemento", "bairro", "cep", "municipio_id"]
    ].drop_duplicates(subset=["cnpj", "nome_rua", "numero_rua", "municipio_id"])

    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO anp.dim_posto
                (cnpj, revenda, bandeira, nome_rua, numero_rua, complemento, bairro, cep, municipio_id)
            VALUES %s
            ON CONFLICT (cnpj, nome_rua, numero_rua, municipio_id) DO NOTHING
            """,
            distintos.values.tolist(),
        )
        conn.commit()
        cur.execute(
            "SELECT posto_id, cnpj, nome_rua, numero_rua, municipio_id FROM anp.dim_posto"
        )
        return {(row[1], row[2], row[3], row[4]): row[0] for row in cur.fetchall()}


def carregar_dim_combustivel(conn, df: pd.DataFrame) -> dict:
    distintos = df[["produto_raw", "categoria_combustivel"]].drop_duplicates()
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO anp.dim_combustivel (produto_raw, categoria)
            VALUES %s
            ON CONFLICT (produto_raw) DO NOTHING
            """,
            distintos.values.tolist(),
        )
        conn.commit()
        cur.execute("SELECT combustivel_id, produto_raw FROM anp.dim_combustivel")
        return {row[1]: row[0] for row in cur.fetchall()}


def carregar_dim_tempo(conn, df: pd.DataFrame) -> dict:
    datas = df["data_coleta"].drop_duplicates()
    linhas = [
        (d.date(), d.isocalendar()[0], d.month, d.isocalendar()[1])
        for d in datas
    ]
    # (data, ano, mes, semana_iso) -- ajustar ordem pro schema (data_coleta, ano, mes, semana_iso)
    linhas = [(d, ano, mes, semana) for (d, ano, mes, semana) in linhas]
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO anp.dim_tempo (data_coleta, ano, mes, semana_iso)
            VALUES %s
            ON CONFLICT (data_coleta) DO NOTHING
            """,
            linhas,
        )
        conn.commit()
        cur.execute("SELECT tempo_id, data_coleta FROM anp.dim_tempo")
        return {row[1]: row[0] for row in cur.fetchall()}


def carregar_fatos(conn, df: pd.DataFrame, mapa_municipio, mapa_posto, mapa_combustivel, mapa_tempo):
    df = df.copy()
    df["municipio_id"] = df.apply(
        lambda r: mapa_municipio[(r["municipio"], r["estado_sigla"])], axis=1
    )
    df["posto_id"] = df.apply(
        lambda r: mapa_posto[(r["cnpj"], r["nome_rua"], r["numero_rua"], r["municipio_id"])], axis=1
    )
    df["combustivel_id"] = df["produto_raw"].map(mapa_combustivel)
    df["tempo_id"] = df["data_coleta"].apply(lambda d: mapa_tempo[d.date()])

    linhas = df[
        ["posto_id", "tempo_id", "combustivel_id", "valor_venda", "valor_compra", "unidade_medida"]
    ].values.tolist()

    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO anp.fact_preco
                (posto_id, tempo_id, combustivel_id, valor_venda, valor_compra, unidade_medida)
            VALUES %s
            ON CONFLICT (posto_id, tempo_id, combustivel_id) DO NOTHING
            """,
            linhas,
        )
        conn.commit()
    print(f"[carregar_fatos] {len(linhas):,} linhas processadas (duplicatas ignoradas via ON CONFLICT).")


def carregar_mes_completo(df_limpo: pd.DataFrame):
    """Orquestra a carga completa de um DataFrame já limpo pelo clean.py."""
    conn = conectar()
    try:
        mapa_municipio = carregar_dim_municipio(conn, df_limpo)
        mapa_posto = carregar_dim_posto(conn, df_limpo, mapa_municipio)
        mapa_combustivel = carregar_dim_combustivel(conn, df_limpo)
        mapa_tempo = carregar_dim_tempo(conn, df_limpo)
        carregar_fatos(conn, df_limpo, mapa_municipio, mapa_posto, mapa_combustivel, mapa_tempo)
    finally:
        conn.close()


if __name__ == "__main__":
    import sys
    sys.path.insert(0, "src")
    from transform.clean import ler_arquivo_bruto, limpar_dataframe

    CAMINHO = "data/raw/2024/2024-06-diesel_gnv.csv"
    print(f"Lendo e limpando {CAMINHO}...")
    df_limpo = limpar_dataframe(ler_arquivo_bruto(CAMINHO))
    print(f"Carregando {len(df_limpo):,} linhas no Postgres...")
    carregar_mes_completo(df_limpo)
    print("Concluído.")
