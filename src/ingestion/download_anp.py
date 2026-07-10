"""
Download dos arquivos mensais da série histórica de preços da ANP.

Cobre o formato "mensal" (2023 em diante). O formato semestral mais antigo
(2004-2022, arquivo único 'Combustíveis automotivos') fica para a fase de
extensão histórica, depois do MVP validado.

Padrões de URL confirmados em 2026-07 (podem mudar de novo — a ANP já trocou
o padrão pelo menos uma vez):
  - 2023 a 2025: .../dsan/{ano}/precos-{grupo}-{MM}.csv
  - 2026:        .../dsan/{ano}/{MM}-dados-abertos-precos-{grupo}.csv (ou .xlsx)

ATENÇÃO: abril/2026 foi publicado em .xlsx em vez de .csv (confirmado).
Este script baixa o arquivo com a extensão correta, mas o parser em
clean.py hoje só lê .csv. Meses em .xlsx precisam de validação extra
antes de entrar no pipeline — não assuma que o schema interno é igual.
"""
from __future__ import annotations

import os
import requests

BASE_URL = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/dsan"

# grupo -> nome usado na URL
GRUPOS = {
    "gasolina_etanol": "gasolina-etanol",
    "diesel_gnv": "diesel-gnv",
}


def montar_url(ano: int, mes: int, grupo: str) -> tuple[str, str]:
    """Retorna (url, extensao_provavel) para o mês/grupo pedido."""
    if grupo not in GRUPOS:
        raise ValueError(f"Grupo desconhecido: {grupo}. Use um de {list(GRUPOS)}")
    nome_grupo = GRUPOS[grupo]
    mm = f"{mes:02d}"

    if ano <= 2025:
        # padrão 2023-2025
        url = f"{BASE_URL}/{ano}/precos-{nome_grupo}-{mm}.csv"
        return url, "csv"
    else:
        # padrão 2026+ — abril/2026 é .xlsx; demais meses conhecidos são .csv.
        # Não há como saber a extensão sem checar; tenta .csv primeiro.
        url = f"{BASE_URL}/{ano}/{mm}-dados-abertos-precos-{nome_grupo}.csv"
        return url, "csv"


def baixar_mes(ano: int, mes: int, grupo: str, destino_dir: str) -> str:
    """Baixa o arquivo de um mês/grupo. Retorna o caminho local salvo.
    Levanta erro claro se o servidor não retornar 200 — não salva lixo."""
    url, ext = montar_url(ano, mes, grupo)
    os.makedirs(destino_dir, exist_ok=True)
    destino = os.path.join(destino_dir, f"{ano}-{mes:02d}-{grupo}.{ext}")

    resposta = requests.get(url, timeout=60)
    if resposta.status_code != 200:
        raise RuntimeError(
            f"Falha ao baixar {url} (status {resposta.status_code}). "
            "Se for 404, o padrão de nome pode ter mudado de novo para este "
            "período — confira manualmente na página da ANP antes de reexecutar."
        )

    with open(destino, "wb") as f:
        f.write(resposta.content)

    print(f"[baixar_mes] Salvo: {destino} ({len(resposta.content):,} bytes)")
    return destino


if __name__ == "__main__":
    # Teste manual de 1 mês real antes de escalar — não rode em loop ainda.
    caminho = baixar_mes(2024, 6, "diesel_gnv", "data/raw/2024")
    print(f"OK: {caminho}")
