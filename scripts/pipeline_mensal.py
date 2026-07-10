"""
Orquestra o pipeline completo para o range do MVP: 2023-01 até o mês mais
recente disponível, para os dois grupos (gasolina_etanol, diesel_gnv).

Um mês/grupo que falhar (404, formato inesperado, etc.) é registrado e
pulado -- não derruba o processamento dos demais. Ao final, imprime um
resumo com sucessos e falhas, para você decidir o que investigar.

Idempotente: se um arquivo já foi baixado, não baixa de novo. Se os dados
já foram carregados, o ON CONFLICT do loader evita duplicar.
"""
from __future__ import annotations

import os
import sys
from datetime import date

sys.path.insert(0, "src")

from ingestion.download_anp import baixar_mes, GRUPOS
from transform.clean import ler_arquivo_bruto, limpar_dataframe
from load.loader import carregar_mes_completo

import datetime

INICIO = (2023, 1)
_hoje = datetime.date.today()
FIM = (_hoje.year, _hoje.month)  # sempre o mês corrente -- meses ainda não publicados falham com 404 e são pulados normalmente


def gerar_meses(inicio, fim):
    ano, mes = inicio
    while (ano, mes) <= fim:
        yield ano, mes
        mes += 1
        if mes > 12:
            mes = 1
            ano += 1


def processar_mes(ano: int, mes: int, grupo: str, resultados: list):
    destino_dir = f"data/raw/{ano}"
    caminho_esperado = os.path.join(destino_dir, f"{ano}-{mes:02d}-{grupo}.csv")

    try:
        if os.path.exists(caminho_esperado):
            print(f"[{ano}-{mes:02d} {grupo}] já baixado, pulando download.")
            caminho = caminho_esperado
        else:
            caminho = baixar_mes(ano, mes, grupo, destino_dir)

        if not caminho.endswith(".csv"):
            raise RuntimeError(f"Arquivo não é .csv ({caminho}) — precisa de tratamento manual (provável .xlsx).")

        df_limpo = limpar_dataframe(ler_arquivo_bruto(caminho))
        carregar_mes_completo(df_limpo)
        resultados.append((ano, mes, grupo, "OK", len(df_limpo)))
        print(f"[{ano}-{mes:02d} {grupo}] OK — {len(df_limpo):,} linhas carregadas.\n")

    except Exception as e:
        resultados.append((ano, mes, grupo, f"FALHOU: {e}", 0))
        print(f"[{ano}-{mes:02d} {grupo}] FALHOU: {e}\n")


def main():
    resultados = []
    for ano, mes in gerar_meses(INICIO, FIM):
        for grupo in GRUPOS:
            processar_mes(ano, mes, grupo, resultados)

    print("\n" + "=" * 60)
    print("RESUMO")
    print("=" * 60)
    ok = [r for r in resultados if r[3] == "OK"]
    falhas = [r for r in resultados if r[3] != "OK"]
    print(f"Sucesso: {len(ok)} / {len(resultados)}")
    total_linhas = sum(r[4] for r in ok)
    print(f"Total de linhas carregadas: {total_linhas:,}")
    if falhas:
        print(f"\nFalhas ({len(falhas)}):")
        for ano, mes, grupo, status, _ in falhas:
            print(f"  {ano}-{mes:02d} {grupo}: {status}")


if __name__ == "__main__":
    main()