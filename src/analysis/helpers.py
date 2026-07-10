"""
Funções reutilizáveis pelos notebooks de análise (src/analysis/).

Extraídas do notebook 01 depois de validar contra dado real:
- agregação por semana ISO (não data exata) evita picos espúrios por
  amostragem em múltiplos dias dentro da mesma semana
- reindexação pro range completo de semanas expõe buracos de cobertura
  amostral como NaN, em vez de esconder atrás de uma linha reta

ARMADILHA CONHECIDA (bug real encontrado no notebook 04):
A coluna `dim_tempo.ano` é ANO ISO (de isocalendar()), correta só quando
pareada com `semana_iso`. NUNCA pareie `dim_tempo.ano` com `dim_tempo.mes`
(mês de calendário) -- perto da virada do ano, uma data como 29/12/2025
cai na semana ISO 1 de 2026, gerando a combinação inexistente "2026-12".
Para qualquer análise em granularidade MENSAL, use
EXTRACT(YEAR FROM data_coleta) e EXTRACT(MONTH FROM data_coleta) direto
da data, nunca as colunas `ano`/`mes` já armazenadas juntas.
"""
from __future__ import annotations

import os
from datetime import date, timedelta

import pandas as pd
import psycopg2
from dotenv import load_dotenv


def get_connection():
    load_dotenv("../.env")
    return psycopg2.connect(
        host=os.getenv("PGHOST"), port=os.getenv("PGPORT"),
        dbname=os.getenv("PGDATABASE"), user=os.getenv("PGUSER"),
        password=os.getenv("PGPASSWORD"),
    )


def semanas_completas_do_projeto(conn) -> list[tuple[int, int]]:
    """Lista de (ano_iso, semana_iso) cobrindo todo o range de dados carregados."""
    cur = conn.cursor()
    cur.execute("SELECT MIN(data_coleta), MAX(data_coleta) FROM anp.dim_tempo")
    data_min, data_max = cur.fetchone()

    semanas = []
    d = date.fromisocalendar(*data_min.isocalendar()[0:2], 1)
    limite = date.fromisocalendar(*data_max.isocalendar()[0:2], 1)
    while d <= limite:
        ano_iso, semana_iso, _ = d.isocalendar()
        semanas.append((ano_iso, semana_iso))
        d += timedelta(weeks=1)
    return semanas


def reindexar_semanas_completas(
    df: pd.DataFrame, chaves: list[tuple], coluna_chave: list[str], semanas_completas: list[tuple]
) -> pd.DataFrame:
    """Reindexa um DataFrame agrupado por (coluna_chave..., ano, semana_iso) pro
    range completo de semanas, preenchendo com NaN onde faltar (buraco exposto,
    não escondido atrás de interpolação linear)."""
    blocos = []
    for chave in chaves:
        filtro = pd.Series(True, index=df.index)
        for col, val in zip(coluna_chave, chave):
            filtro &= df[col] == val
        sub = df[filtro].set_index(["ano", "semana_iso"]).reindex(semanas_completas)
        for col, val in zip(coluna_chave, chave):
            sub[col] = val
        sub = sub.reset_index().rename(columns={"level_0": "ano", "level_1": "semana_iso"})
        blocos.append(sub)
    return pd.concat(blocos, ignore_index=True)


def semana_para_data(ano: int, semana_iso: int):
    return date.fromisocalendar(ano, semana_iso, 1)


# Bug real encontrado via Power BI (usuário notou "SP" no ranking de bandeiras):
# 33 postos têm bandeira = 'SP' -- sigla de estado vazando pro campo bandeira,
# provavelmente erro de cadastro na fonte ANP. Confirmado que só 'SP' tem esse
# problema (nenhuma outra sigla de UF aparece como bandeira), mas trato de forma
# genérica pra proteger contra o mesmo erro aparecer em outra sigla numa carga futura.
SIGLAS_UF = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG",
    "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}


def bandeira_e_valida(bandeira) -> bool:
    """False para bandeira nula/vazia OU igual a uma sigla de UF (erro de cadastro
    conhecido). Usar sempre que for tratar 'BRANCA'/ausência de bandeira como
    concorrente independente (HHI, clustering) ou excluir do ranking de bandeiras."""
    if pd.isna(bandeira) or bandeira in ("", "BRANCA"):
        return False
    if bandeira in SIGLAS_UF:
        return False
    return True


def salvar_resultado(conn, nome_tabela: str, df: pd.DataFrame, colunas: list[str]):
    """Grava um DataFrame numa tabela anp.resultado_* -- TRUNCATE + INSERT
    (é uma 'foto' do resultado mais recente, não histórico incremental).
    Usado pelos notebooks pra persistir resultados que só existiam em Python
    (HHI, clustering, atípicos, previsão), pro Power BI conseguir consumir."""
    import psycopg2.extras

    linhas = df[colunas].values.tolist()
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE TABLE anp.{nome_tabela}")
        psycopg2.extras.execute_values(
            cur,
            f"INSERT INTO anp.{nome_tabela} ({', '.join(colunas)}) VALUES %s",
            linhas,
        )
    conn.commit()
    print(f"[salvar_resultado] {len(linhas):,} linhas gravadas em anp.{nome_tabela}.")