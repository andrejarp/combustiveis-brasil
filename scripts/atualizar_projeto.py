"""
Orquestrador da atualização mensal completa do projeto.

Roda, em sequência:
1. pipeline_mensal.py -- baixa e carrega meses novos da ANP (idempotente,
   meses já carregados são pulados; meses ainda não publicados falham com
   404 esperado, sem travar o resto).
2. ingest_ipca.py -- atualiza o IPCA até o mês corrente.
3. Reexecuta, via jupyter nbconvert (sem abrir interface), os notebooks que
   geram as tabelas anp.resultado_* consumidas pelo Power BI.

Uso:
    python scripts/atualizar_projeto.py

Cada execução gera um arquivo de log em logs/atualizacao_AAAA-MM-DD_HHhMM.log
com tudo que aparece no terminal, além de imprimir na tela normalmente.

Ao final, é preciso abrir o Power BI Desktop e clicar em "Atualizar"
manualmente -- não existe forma de automatizar essa parte a partir daqui.
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NOTEBOOKS_COM_EXPORTACAO = [
    "03_deteccao_atipicos.ipynb",
    "08_volatilidade_posto.ipynb",
    "09_inflacao_ipca.ipynb",
    "10_paridade_etanol_gasolina.ipynb",
    "12_hhi_concentracao.ipynb",
    "13_clustering_municipios.ipynb",
    "14_previsao_preco.ipynb", 
]


class Tee:
    """Escreve simultaneamente no terminal (stdout original) e num arquivo de log."""

    def __init__(self, arquivo_log):
        self.terminal = sys.stdout
        self.arquivo_log = arquivo_log

    def write(self, mensagem):
        self.terminal.write(mensagem)
        self.arquivo_log.write(mensagem)

    def flush(self):
        self.terminal.flush()
        self.arquivo_log.flush()


def rodar(comando: list[str], descricao: str, cwd: Path = RAIZ) -> bool:
    print(f"\n{'=' * 70}\n{descricao}\n{'=' * 70}")
    resultado = subprocess.run(
        comando, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace",  # nbconvert escreve UTF-8; sem isso o Windows decodifica em cp1252 e quebra no "Á" do caminho
    )
    print(resultado.stdout)
    if resultado.returncode != 0:
        print(f"\n[ATENÇÃO] '{descricao}' terminou com código de erro {resultado.returncode}.")
        return False
    return True


def main():
    pasta_logs = RAIZ / "logs"
    pasta_logs.mkdir(exist_ok=True)
    nome_log = f"atualizacao_{datetime.now().strftime('%Y-%m-%d_%Hh%M')}.log"
    caminho_log = pasta_logs / nome_log

    with open(caminho_log, "w", encoding="utf-8") as arquivo_log:
        stdout_original = sys.stdout
        sys.stdout = Tee(arquivo_log)
        try:
            _executar_atualizacao()
        finally:
            sys.stdout = stdout_original

    print(f"\nLog completo salvo em: {caminho_log}")


def _executar_atualizacao():
    sucesso_total = True

    if not rodar([sys.executable, "scripts/pipeline_mensal.py"], "Etapa 1/5 -- Ingestão ANP (meses novos)"):
        sucesso_total = False

    if not rodar([sys.executable, "src/ingestion/ingest_ipca.py"], "Etapa 2/5 -- Atualização do IPCA"):
        sucesso_total = False

    print(f"\n{'=' * 70}\nEtapa 3/5 -- Reexecutando notebooks de exportação pro Power BI\n{'=' * 70}")
    falhas_notebook = []
    for nb in NOTEBOOKS_COM_EXPORTACAO:
        ok = rodar(
            [sys.executable, "-m", "jupyter", "nbconvert",
             "--to", "notebook", "--execute", "--inplace",
             "--ExecutePreprocessor.timeout=1200",
             nb],
            f"Notebook: {nb}",
            cwd=RAIZ / "notebooks",
        )
        if not ok:
            falhas_notebook.append(nb)
            sucesso_total = False

    if falhas_notebook:
        print("\n[ATENÇÃO] Etapas 4/5 e 5/5 (análises avançadas e painel HTML) puladas: há notebooks com falha e o painel leria resultados defasados.")
    else:
        if not rodar([sys.executable, "scripts/analises_avancadas.py"], "Etapa 4/5 -- Análises avançadas (Python)"):
            sucesso_total = False
        if not rodar([sys.executable, "scripts/gerar_painel_html.py"], "Etapa 5/5 -- Gerando painel HTML (docs/painel)"):
            sucesso_total = False

    print(f"\n{'=' * 70}\nRESUMO DA ATUALIZAÇÃO\n{'=' * 70}")
    if falhas_notebook:
        print(f"Notebooks que falharam: {falhas_notebook}")
    else:
        print("Todos os notebooks de exportação rodaram sem erro.")

    if sucesso_total:
        print("\nTudo certo. Passo final MANUAL: abra o Power BI Desktop e clique em 'Atualizar'.")
    else:
        print("\nAlgo falhou acima -- revise antes de considerar a atualização completa.")


if __name__ == "__main__":
    main()