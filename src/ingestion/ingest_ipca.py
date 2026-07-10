"""
Busca o IPCA mensal (geral + Gasolina/Etanol/Óleo diesel) via API de
Agregados do IBGE e carrega em anp.fact_ipca.

Códigos confirmados via /agregados/7060/metadados (não chutados):
  variável 63   = IPCA - Variação mensal
  classificação 315 = Geral, grupo, subgrupo, item e subitem
  categorias: 7169=Índice geral, 7657=Gasolina, 7658=Etanol, 7659=Óleo diesel

Símbolos especiais do IBGE (ver documentação da API de Agregados):
  '-'   = zero (não resultante de arredondamento)
  '..'  = não se aplica
  '...' = dado não disponível
  'X'   = dado omitido para evitar individualização
Todos viram NULL no banco -- não são erro, são convenção de divulgação do IBGE.
"""
from __future__ import annotations

import os
import sys
import requests
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv

load_dotenv()

CATEGORIAS = {
    "7169": "Geral",
    "7657": "Gasolina",
    "7658": "Etanol",
    "7659": "Óleo diesel",
}

SIMBOLOS_ESPECIAIS = {"-", "..", "...", "X"}


def montar_url(periodo_inicio: str, periodo_fim: str) -> str:
    ids_categorias = ",".join(CATEGORIAS.keys())
    return (
        f"https://servicodados.ibge.gov.br/api/v3/agregados/7060"
        f"/periodos/{periodo_inicio}-{periodo_fim}"
        f"/variaveis/63?localidades=N1[all]&classificacao=315[{ids_categorias}]"
    )


def buscar_ipca(periodo_inicio: str, periodo_fim: str) -> list[tuple]:
    """Retorna lista de (ano, mes, subitem, variacao_mensal ou None)."""
    url = montar_url(periodo_inicio, periodo_fim)
    resposta = requests.get(url, timeout=30)
    if resposta.status_code != 200:
        raise RuntimeError(f"Falha ao buscar IPCA: {url} (status {resposta.status_code})")

    dados = resposta.json()
    linhas = []
    for variavel in dados:
        for resultado in variavel.get("resultados", []):
            # categoria vem como dict {"7657": "5104001.Gasolina"} dentro de classificacoes[0]
            categoria_dict = resultado["classificacoes"][0]["categoria"]
            categoria_id = list(categoria_dict.keys())[0]
            subitem = CATEGORIAS.get(categoria_id, categoria_dict[categoria_id])

            for serie_localidade in resultado.get("series", []):
                for periodo, valor in serie_localidade["serie"].items():
                    ano = int(periodo[:4])
                    mes = int(periodo[4:6])
                    if valor in SIMBOLOS_ESPECIAIS:
                        valor_num = None
                    else:
                        valor_num = float(valor.replace(",", "."))
                    linhas.append((ano, mes, subitem, valor_num))
    return linhas


def carregar_ipca(linhas: list[tuple]):
    conn = psycopg2.connect(
        host=os.getenv("PGHOST"), port=os.getenv("PGPORT"),
        dbname=os.getenv("PGDATABASE"), user=os.getenv("PGUSER"),
        password=os.getenv("PGPASSWORD"),
    )
    try:
        with conn.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO anp.fact_ipca (ano, mes, subitem, variacao_mensal)
                VALUES %s
                ON CONFLICT (ano, mes, subitem) DO UPDATE
                    SET variacao_mensal = EXCLUDED.variacao_mensal
                """,
                linhas,
            )
        conn.commit()
    finally:
        conn.close()
    print(f"[carregar_ipca] {len(linhas):,} linhas carregadas/atualizadas.")


if __name__ == "__main__":
    import datetime
    hoje = datetime.date.today()
    periodo_fim = f"{hoje.year}{hoje.month:02d}"
    linhas = buscar_ipca("202301", periodo_fim)
    print(f"Buscadas {len(linhas)} linhas. Amostra das 5 primeiras:")
    for l in linhas[:5]:
        print(f"  {l}")
    carregar_ipca(linhas)