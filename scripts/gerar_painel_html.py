"""
Gera o painel HTML (docs/painel/index.html + dados.json) a partir do PostgreSQL.

Uso (na raiz do projeto):
    python scripts/gerar_painel_html.py             # consulta o banco, grava dados.json e index.html
    python scripts/gerar_painel_html.py --so-html   # só reaplica o template sobre o dados.json existente

Fontes:
  - Séries, mapa por UF e por bandeira: calculadas direto de anp.fact_preco.
  - Inflação, KPIs, HHI, clusters, atípicos, volatilidade, previsão e paridade:
    lidas das tabelas anp.resultado_* (populadas pelos notebooks da etapa 3).
    Por isso este script deve rodar DEPOIS dos notebooks.

Definição de produto: gasolina = GASOLINA comum (produto_raw), SEM aditivada, igual aos notebooks 09 e 14
(misturar aditivada infla o preço em ~R$ 0,09 e depende da proporção na amostra); etanol = ETANOL;
diesel = categoria DIESEL (comum + S10; a migração S500->S10 pode contaminar a tendência).

Atenção: agregação mensal usa EXTRACT(YEAR/MONTH FROM data_coleta), nunca
dim_tempo.ano (ano ISO) -- ver aviso em src/analysis/helpers.py.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "docs" / "painel"
TEMPLATE = Path(__file__).resolve().parent / "painel_template.html"
MARCADOR = "/*__DADOS__*/null"

MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
CATEG = {"GASOLINA": "gas", "ETANOL": "eth", "DIESEL": "die"}
MIN_POSTOS_BANDEIRA = 100

REF_ETH = [4.071, 4.016, 4.131, 4.164, 4.179, 4.006, 4.076, 3.944, 3.949, 3.9, 3.849, 3.777]  # jan-dez/2023, Power BI

# O banco guarda nomes sem acento e em maiúsculas; estes ajustes cobrem os casos comuns.
BANDEIRAS = {"BRANCA": "Bandeira branca", "RAIZEN": "Raízen", "SABBÁ": "Sabbá", "SABBA": "Sabbá",
             "VIBRA ENERGIA": "Vibra Energia"}
PALAVRAS = {"SAO": "São", "JOSE": "José", "BRASILIA": "Brasília", "GOIANIA": "Goiânia",
            "MACEIO": "Maceió", "BELEM": "Belém", "CUIABA": "Cuiabá", "VITORIA": "Vitória",
            "FLORIANOPOLIS": "Florianópolis", "SALVADOR": "Salvador", "ARACAJU": "Aracaju",
            "DE": "de", "DO": "do", "DA": "da", "DOS": "dos", "DAS": "das", "E": "e",
            "REBOUCAS": "Rebouças", "AUTOMOTIVO": "Automotivo", "SERVICOS": "Serviços",
            "AUSTRIA": "Áustria", "TATUI": "Tatuí", "CARAPICUIBA": "Carapicuíba"}
SUFIXOS = (" LTDA.", " LTDA", " S.A.", " S/A", " EIRELI", " ME", " EPP")


def conectar():
    import psycopg2
    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env")  # caminho explícito: não depende do diretório de execução
    return psycopg2.connect(
        host=os.getenv("PGHOST"), port=os.getenv("PGPORT"), dbname=os.getenv("PGDATABASE"),
        user=os.getenv("PGUSER"), password=os.getenv("PGPASSWORD"),
    )


def bonito(txt: str | None) -> str:
    if not txt:
        return ""
    t = txt.strip().upper()
    for s in SUFIXOS:
        if t.endswith(s):
            t = t[: -len(s)].strip()
    return " ".join(PALAVRAS.get(p, p.capitalize()) for p in t.split())


def bandeira(txt: str) -> str:
    return BANDEIRAS.get(txt.strip().upper(), bonito(txt))


def f(x, nd=4):
    return None if x is None else round(float(x), nd)


def consultar(cur, sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchall()


def montar_dados(conn) -> dict:
    cur = conn.cursor()

    # ---- meta ----
    coletas = consultar(cur, "SELECT COUNT(*) FROM anp.fact_preco")[0][0]
    postos = consultar(cur, "SELECT COUNT(*) FROM anp.dim_posto")[0][0]
    municipios = consultar(cur, "SELECT COUNT(DISTINCT municipio_id) FROM anp.dim_posto")[0][0]
    ultima = consultar(cur, "SELECT MAX(data_coleta) FROM anp.dim_tempo")[0][0]

    # ---- preço médio mensal (ano/mês de CALENDÁRIO) ----
    rows = consultar(cur, """
        SELECT EXTRACT(YEAR FROM t.data_coleta)::int, EXTRACT(MONTH FROM t.data_coleta)::int,
               CASE WHEN c.produto_raw = 'GASOLINA' THEN 'GASOLINA' WHEN c.categoria IN ('ETANOL','DIESEL') THEN c.categoria END AS cat, AVG(f.valor_venda)
        FROM anp.fact_preco f
        JOIN anp.dim_tempo t USING (tempo_id)
        JOIN anp.dim_combustivel c USING (combustivel_id)
        WHERE (c.produto_raw = 'GASOLINA' OR c.categoria IN ('ETANOL','DIESEL')) AND f.valor_venda IS NOT NULL
        GROUP BY 1, 2, 3
    """)
    preco = {}
    for a, m, cat, v in rows:
        preco.setdefault((a, m), {})[CATEG[cat]] = float(v)
    meses_p = sorted(k for k, v in preco.items() if len(v) == 3)

    # ---- inflação (tabela de resultado) ----
    serie = {(a, m): (ia, ig, ic) for a, m, ia, ig, ic in consultar(cur, """
        SELECT ano, mes, indice_anp, indice_ipca_gasolina, indice_ipca_geral
        FROM anp.resultado_serie_inflacao ORDER BY ano, mes""")}
    meses = [k for k in meses_p if k in serie]
    descartados = sorted(set(meses_p) ^ set(meses))
    if descartados:
        print(f"[aviso] meses fora da interseção preço x inflação (descartados): {descartados}")
    lab = [f"{MES[m-1]}/{str(a)[2:]}" for a, m in meses]
    P = {k: [round(preco[mm][k], 3) for mm in meses] for k in ("gas", "eth", "die")}
    IDX = {"anp": [f(serie[mm][0], 2) for mm in meses],
           "ipg": [f(serie[mm][1], 2) for mm in meses],
           "ipc": [f(serie[mm][2], 2) for mm in meses]}

    # ---- KPIs ----
    k = consultar(cur, """SELECT inflacao_acumulada_anp, inflacao_acumulada_ipca_gasolina,
                                 inflacao_acumulada_ipca_geral
                          FROM anp.resultado_kpis_gerais ORDER BY id DESC LIMIT 1""")[0]
    # preço e variação do último mês vêm da série (não da tabela de KPI, que pode estar defasada)
    KPI = {"preco": P["gas"][-1], "varMes": round((P["gas"][-1] / P["gas"][-2] - 1) * 100, 3),
           "anp": f(k[0], 2), "ipg": f(k[1], 2), "ipc": f(k[2], 2)}

    # ---- preço médio por UF ----
    uf = {}
    for sig, cat, v in consultar(cur, """
        SELECT m.estado_sigla, CASE WHEN c.produto_raw = 'GASOLINA' THEN 'GASOLINA' WHEN c.categoria IN ('ETANOL','DIESEL') THEN c.categoria END AS cat, AVG(f.valor_venda)
        FROM anp.fact_preco f
        JOIN anp.dim_posto p USING (posto_id)
        JOIN anp.dim_municipio m USING (municipio_id)
        JOIN anp.dim_combustivel c USING (combustivel_id)
        WHERE (c.produto_raw = 'GASOLINA' OR c.categoria IN ('ETANOL','DIESEL')) AND f.valor_venda IS NOT NULL
        GROUP BY 1, 2"""):
        uf.setdefault(sig, {})[CATEG[cat]] = round(float(v), 3)
    UF = {s: [v["gas"], v["eth"], v["die"]] for s, v in sorted(uf.items()) if len(v) == 3}

    # ---- preço médio por bandeira (>=100 postos em cada combustível) ----
    band = {}
    for b, cat, n, v in consultar(cur, """
        SELECT p.bandeira, CASE WHEN c.produto_raw = 'GASOLINA' THEN 'GASOLINA' WHEN c.categoria IN ('ETANOL','DIESEL') THEN c.categoria END AS cat, COUNT(DISTINCT f.posto_id), AVG(f.valor_venda)
        FROM anp.fact_preco f
        JOIN anp.dim_posto p USING (posto_id)
        JOIN anp.dim_combustivel c USING (combustivel_id)
        WHERE (c.produto_raw = 'GASOLINA' OR c.categoria IN ('ETANOL','DIESEL')) AND f.valor_venda IS NOT NULL
          AND p.bandeira IS NOT NULL
        GROUP BY 1, 2"""):
        band.setdefault(b, {})[CATEG[cat]] = (int(n), round(float(v), 3))
    BAND = {}
    for b, v in sorted(band.items(), key=lambda kv: -kv[1].get("gas", (0, 0))[0]):
        if len(v) == 3 and all(n >= MIN_POSTOS_BANDEIRA for n, _ in v.values()):
            BAND[bandeira(b)] = [v["gas"][1], v["eth"][1], v["die"][1]]

    # ---- paridade etanol/gasolina ----
    PAR = {s: [int(n), f(r), f(p)] for s, n, r, p in consultar(cur, """
        SELECT estado_sigla, n_semanas, razao_media, pct_semanas_compensa_etanol
        FROM anp.resultado_paridade_estado ORDER BY estado_sigla""")}

    # ---- HHI ----
    cores_hhi = ["#5EE6B8", "#FFB547", "#FF6B6B"]
    hh = consultar(cur, """SELECT classificacao, COUNT(*), AVG(hhi) FROM anp.resultado_hhi_municipio
                           GROUP BY 1 ORDER BY AVG(hhi)""")
    HHI = [[(c or "n/d").replace("_", " ").capitalize(), int(n), round(float(a)), cores_hhi[min(i, 2)]]
           for i, (c, n, a) in enumerate(hh)]

    # ---- clusters (nomes por regra, ver nomear_clusters) ----
    cl = consultar(cur, """
        SELECT cluster, COUNT(*), AVG(preco_medio), AVG(n_postos), AVG(hhi),
               AVG(dispersao_cv), AVG(volatilidade_temporal)
        FROM anp.resultado_cluster_municipio GROUP BY 1 ORDER BY 1""")
    mun = consultar(cur, """
        SELECT cluster, municipio, preco_medio, n_postos, hhi, dispersao_cv, volatilidade_temporal
        FROM anp.resultado_cluster_municipio""")
    ex = exemplos_cluster(mun)
    CL = nomear_clusters(cl, ex)

    # ---- postos atípicos / voláteis ----
    caros = consultar(cur, """
        SELECT revenda, bandeira, n_semanas, desvio_medio, municipio FROM anp.resultado_posto_atipico
        WHERE classificacao = 'PERSISTENTEMENTE_CARO' ORDER BY desvio_medio DESC LIMIT 10""")
    CAROS = [[bonito(r), bandeira(b or ""), int(n), f(d), bonito(m)] for r, b, n, d, m in caros]
    nc = consultar(cur, """SELECT classificacao, COUNT(*), AVG(desvio_medio)
                           FROM anp.resultado_posto_atipico GROUP BY 1""")
    nmap = {c: [int(n), f(a)] for c, n, a in nc}
    NCAROS = nmap.get("PERSISTENTEMENTE_CARO", [0, 0])
    NBARATOS = nmap.get("PERSISTENTEMENTE_BARATO", [0, 0])
    VOL = [[bonito(r), bandeira(b or ""), bonito(m), f(v)] for r, b, m, v in consultar(cur, """
        SELECT revenda, bandeira, municipio, volatilidade_residual
        FROM anp.resultado_volatilidade_posto ORDER BY volatilidade_residual DESC LIMIT 15""")]

    # ---- previsão (últimas 12 semanas) ----
    pv = consultar(cur, """SELECT ano, semana_iso, preco_real, preco_previsto_modelo, preco_previsto_baseline
                           FROM anp.resultado_previsao ORDER BY ano DESC, semana_iso DESC LIMIT 12""")[::-1]
    # resultado_previsao.preco_real é o ALVO (preço da semana seguinte à de origem): rotula pela semana-alvo
    def semana_alvo(a, sem):
        return f"S{(date.fromisocalendar(int(a), int(sem), 1) + timedelta(days=7)).isocalendar()[1]}"
    FC = {"l": [semana_alvo(a, s) for a, s, *_ in pv], "real": [f(r, 3) for *_, r, _, _ in pv],
          "mod": [f(m, 3) for *_, m, _ in pv], "base": [f(b, 3) for *_, b in pv]}

    meta = {"coletas": int(coletas), "postos": int(postos), "municipios": int(municipios),
            "inicio": f"{MES[meses[0][1]-1]}/{meses[0][0]}", "fim": f"{MES[meses[-1][1]-1]}/{meses[-1][0]}",
            "ultima_coleta": ultima.strftime("%d/%m/%Y"),
            "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M")}
    return {"LAB": lab, "P": P, "IDX": IDX, "KPI": KPI, "UF": UF, "BAND": BAND, "PAR": PAR, "HHI": HHI,
            "CL": CL, "CAROS": CAROS, "NCAROS": NCAROS, "NBARATOS": NBARATOS, "VOL": VOL, "FC": FC,
            "META": meta}


def exemplos_cluster(mun) -> dict:
    """6 municípios mais PRÓXIMOS do centro de cada cluster (distância euclidiana em z-score), não os maiores."""
    import statistics as st
    cols = list(zip(*[[float(v or 0) for v in r[2:]] for r in mun]))
    mu = [st.fmean(c) for c in cols]
    sd = [st.pstdev(c) or 1.0 for c in cols]
    por = {}
    for r in mun:
        por.setdefault(r[0], []).append((r[1], [(float(v or 0) - mu[k]) / sd[k] for k, v in enumerate(r[2:])]))
    out = {}
    for cid, itens in por.items():
        cen = [st.fmean(v[k] for _, v in itens) for k in range(len(mu))]
        itens.sort(key=lambda t: sum((x - c) ** 2 for x, c in zip(t[1], cen)))
        out[cid] = [bonito(m) for m, _ in itens[:6]]
    return out


def tag_cluster(it, itens) -> str:
    """Só cita atributo em que o cluster é o MAIOR ou o MENOR dos grupos; intermediário não recebe rótulo."""
    partes = []
    for k, (alto, baixo) in {"p": ("mais caro", "mais barato"), "pt": ("mais postos", "menos postos"),
                             "h": ("mais concentrado", "menos concentrado")}.items():
        vals = [x[k] for x in itens]
        if it[k] == max(vals):
            partes.append(alto)
        elif it[k] == min(vals):
            partes.append(baixo)
    outros = [x["v"] for x in itens if x is not it]
    razao = it["v"] / (sum(outros) / len(outros)) if outros and sum(outros) else 1
    if razao >= 1.5:
        partes.append(f"volatilidade {razao:.1f}x a dos outros".replace(".", ","))
    return (", ".join(partes)).capitalize() if partes else "Perfil intermediário"


def nomear_clusters(cl, ex) -> list[dict]:
    """Nome/tag são regra heurística sobre as médias; o modelo só entrega o número do cluster."""
    cores = ["#4CC9F0", "#FF8A65", "#B388FF"]
    itens = [{"id": c, "n": int(n), "p": f(p, 3), "pt": f(pt, 1), "h": round(float(h)),
              "d": f(d, 4), "v": f(v, 4)} for c, n, p, pt, h, d, v in cl]
    if len(itens) != 3:
        for i, it in enumerate(itens):
            it.update(nome=f"Perfil {it['id']}", cor=cores[i % 3], tag="", ex=", ".join(ex[it["id"]]))
        return itens
    inst = max(itens, key=lambda x: x["v"])
    resto = [x for x in itens if x is not inst]
    maduro = max(resto, key=lambda x: x["pt"])
    peq = [x for x in resto if x is not maduro][0]
    nomes = {inst["id"]: ("Instáveis", cores[2]), maduro["id"]: ("Mercados maduros", cores[0]),
             peq["id"]: ("Pequenos e concentrados", cores[1])}
    for it in itens:
        nome, cor = nomes[it["id"]]
        it.update(nome=nome, cor=cor, tag=tag_cluster(it, itens), ex=", ".join(ex[it["id"]]))
    for it in itens:
        it.pop("id")
    return itens


def validar(dados: dict) -> bool:
    ok = True
    print("\nValidação:")
    # 1) a gasolina comum calculada aqui deve reproduzir o índice ANP do notebook 09 (mesma base)
    base, idx = dados["P"]["gas"], dados["IDX"]["anp"]
    ruins = [(dados["LAB"][i], round(100 * base[i] / base[0], 2), idx[i]) for i in range(len(base))
             if abs(100 * base[i] / base[0] - idx[i]) > 0.1]
    if ruins:
        ok = False
        print(f"  [DIVERGE] gasolina vs índice ANP em {len(ruins)} meses; ex.: {ruins[:3]} (mês, calculado, índice)")
    else:
        print("  [OK] gasolina mensal reproduz o índice ANP (resultado_serie_inflacao)")
    # 2) etanol: histórico de 2023 conhecido do Power BI (produto único, não depende da definição de gasolina)
    if dados["LAB"][0] == "jan/23":
        dif = [(dados["LAB"][i], dados["P"]["eth"][i], v) for i, v in enumerate(REF_ETH) if abs(dados["P"]["eth"][i] - v) > 0.002]
        if dif:
            ok = False
            print(f"  [DIVERGE] etanol 2023: {dif[:3]}")
        else:
            print("  [OK] etanol 2023 confere com o Power BI (12 pontos)")
    return ok


def renderizar(dados: dict):
    html = TEMPLATE.read_text(encoding="utf-8")
    if MARCADOR not in html:
        sys.exit(f"Marcador {MARCADOR} não encontrado no template.")
    blob = json.dumps(dados, ensure_ascii=False, default=float).replace("</", "<\\/")
    (SAIDA / "index.html").write_text(html.replace(MARCADOR, blob), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--so-html", action="store_true", help="não consulta o banco; usa dados.json existente")
    args = ap.parse_args()
    SAIDA.mkdir(parents=True, exist_ok=True)
    caminho_json = SAIDA / "dados.json"

    if args.so_html:
        dados = json.loads(caminho_json.read_text(encoding="utf-8"))
    else:
        conn = conectar()
        try:
            dados = montar_dados(conn)
        finally:
            conn.close()
        caminho_json.write_text(json.dumps(dados, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
        validar(dados)

    analises = SAIDA / "analises.json"
    if analises.exists():
        dados["AV"] = json.loads(analises.read_text(encoding="utf-8"))
        caminho_json.write_text(json.dumps(dados, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    else:
        dados.pop("AV", None)
        print("[aviso] docs/painel/analises.json não existe; rode scripts/analises_avancadas.py para as abas avançadas.")

    renderizar(dados)
    m = dados["META"]
    print(f"\nPainel gerado: {SAIDA / 'index.html'}\n  período {m['inicio']} a {m['fim']}, "
          f"dados da ANP até {m['ultima_coleta']}, {len(dados['LAB'])} meses, {len(dados['UF'])} UFs, "
          f"{len(dados['BAND'])} bandeiras")


if __name__ == "__main__":
    main()
