"""
Análises avançadas sobre os preços de revenda (ANP). Grava docs/painel/analises.json,
que o gerar_painel_html.py incorpora ao painel.

Uso (na raiz do projeto):  python scripts/analises_avancadas.py
Dependências extras:        pip install statsmodels scipy

Princípio: o painel anterior usava a média simples por semana, mas a amostra de postos
varia ~30% entre semanas (efeito de composição). Aqui quase tudo parte de VARIAÇÕES
posto a posto entre semanas consecutivas (mesmo posto nas duas pontas), que não sofrem
desse viés. Semana = segunda-feira (date_trunc), não o ano ISO de dim_tempo.

Gasolina = comum (produto_raw), sem aditivada; diesel = comum + S10.

Cada análise é independente: se uma falhar, as outras seguem e o erro vai para
analises.json["erros"].
"""
from __future__ import annotations

import json
import sys
import traceback
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "docs" / "painel"
FUELS = {"GASOLINA": "gas", "ETANOL": "eth", "DIESEL": "die"}
MIN_POSTOS_UF = 30      # UF precisa de >=30 postos para entrar em comparações
MIN_OBS_SEMANA = 10     # mínimo de postos com variação válida numa UF-semana
CLIP = 0.30             # winsoriza variação semanal posto a posto em ±30% (log)
ZERO = 0.0005           # |Δlog| abaixo disso conta como "preço não mudou"


# ---------------------------------------------------------------- utilitários
def limpar(o):
    if isinstance(o, dict):
        return {str(k): limpar(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [limpar(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return None if not np.isfinite(o) else round(float(o), 5)
    if isinstance(o, (pd.Timestamp, datetime)):
        return o.strftime("%Y-%m-%d")
    if isinstance(o, np.ndarray):
        return limpar(o.tolist())
    return o


def rotulo(ts) -> str:
    return pd.Timestamp(ts).strftime("%d/%m/%y")


def matriz(pw: pd.DataFrame, cat: str, min_frac=0.3) -> pd.DataFrame:
    """posto x semana (preço médio da semana). Descarta semanas com amostra muito pequena."""
    W = (pw.loc[pw["cat"] == cat].pivot_table(index="posto_id", columns="semana", values="preco", aggfunc="mean")
         .sort_index(axis=1))
    cnt = W.count()
    return W.loc[:, cnt >= min_frac * cnt.median()]


def variacoes(W: pd.DataFrame) -> pd.DataFrame:
    """Δlog por posto entre colunas observadas adjacentes (winsorizado)."""
    return np.log(W).diff(axis=1).clip(-CLIP, CLIP)


def regular(s: pd.Series) -> pd.Series:
    """Reindexa para grade semanal completa; interpola linearmente em lacunas de cobertura."""
    full = pd.date_range(s.index.min(), s.index.max(), freq="7D")
    return s.reindex(full).interpolate()


def indice_encadeado(W: pd.DataFrame):
    D = variacoes(W)
    m = D.mean(axis=0).fillna(0.0)
    chain = np.exp(m.cumsum()) * 100.0
    simples = W.mean(axis=0)
    escala = simples.iloc[:8].mean() / chain.iloc[:8].mean()
    return D, chain, chain * escala, simples


# ---------------------------------------------------------------- A: índice a posto constante
def a_indice(pw):
    out = {}
    for cat, k in FUELS.items():
        W = matriz(pw, cat)
        D, chain, rs, simples = indice_encadeado(W)
        rs_reg, simp_reg = regular(rs), regular(simples)
        out[k] = {"constante": rs_reg.round(3).tolist(), "simples": simp_reg.round(3).tolist()}
        if k == "gas":
            out["labels"] = [rotulo(d) for d in rs_reg.index]
            out["datas"] = [d.strftime("%Y-%m-%d") for d in rs_reg.index]
            out["lacunas"] = int(len(rs_reg) - len(rs))
            out["n_postos_semana_med"] = int(W.count().median())
    g = np.array(out["gas"]["constante"]) / np.array(out["gas"]["simples"]) - 1
    out["gas"]["vies_max_pct"] = float(np.nanmax(np.abs(g)) * 100)
    ch, sm_ = np.array(out["gas"]["constante"]), np.array(out["gas"]["simples"])
    out["gas"]["var_total_constante_pct"] = float((ch[-1] / ch[0] - 1) * 100)
    out["gas"]["var_total_simples_pct"] = float((sm_[-1] / sm_[0] - 1) * 100)
    return out


# ---------------------------------------------------------------- B: STL + choques
def b_stl(pw):
    from statsmodels.tsa.seasonal import STL
    W = matriz(pw, "GASOLINA")
    _, _, rs, _ = indice_encadeado(W)
    s = regular(rs)
    if len(s) < 110:
        raise ValueError(f"série curta para STL anual ({len(s)} semanas)")
    y = np.log(s)
    r = STL(y, period=52, robust=True).fit()
    var = lambda x: float(np.var(x))
    fs = max(0.0, 1 - var(r.resid) / var(r.seasonal + r.resid))
    ft = max(0.0, 1 - var(r.resid) / var(r.trend + r.resid))
    sazon = pd.Series((np.exp(r.seasonal.values) - 1) * 100, index=y.index)
    por_mes = sazon.groupby(sazon.index.month).mean()
    dl = y.diff().dropna()
    med = dl.median()
    mad = 1.4826 * np.median(np.abs(dl - med))
    z = (dl - med) / mad
    top = z.abs().sort_values(ascending=False).head(8).index
    choques = [{"data": rotulo(d), "var_pct": float((np.exp(dl[d]) - 1) * 100), "z": float(z[d])}
               for d in sorted(top)]
    return {"labels": [rotulo(d) for d in s.index],
            "obs": s.round(3).tolist(), "tendencia": np.exp(r.trend).round(3).tolist(),
            "sazonal_pct": (sazon).round(3).tolist(), "resid_pct": ((np.exp(r.resid.values) - 1) * 100).round(3).tolist(),
            "forca_sazonal": fs, "forca_tendencia": ft,
            "sazonal_mes": [float(por_mes.get(m, np.nan)) for m in range(1, 13)],
            "choques": choques, "mad_pct": float(mad * 100)}


# ---------------------------------------------------------------- C: rigidez e assimetria
def c_rigidez(pw, postos):
    W = matriz(pw, "GASOLINA")
    D = variacoes(W)
    cols = W.columns
    consec = np.diff(cols.values).astype("timedelta64[D]").astype(int) == 7
    A = D.values[:, 1:][:, consec]
    ok = np.isfinite(A)
    arr = A[ok]
    zero = np.abs(arr) < ZERO
    nz = arr[~zero]
    ups, downs = nz[nz > 0], nz[nz < 0]
    pct = lambda v: (np.exp(v) - 1) * 100
    t, p = stats.ttest_ind(pct(ups), -pct(downs), equal_var=False)
    bins = np.arange(-10, 10.01, 0.5)
    cnt, _ = np.histogram(np.clip(pct(nz), -9.99, 9.99), bins=bins)
    bandeira_post = postos.set_index("posto_id")["bandeira"].reindex(W.index)
    top = bandeira_post.value_counts().head(7).index
    por_b = []
    Aall = D.values[:, 1:][:, consec]
    for b in top:
        sel = (bandeira_post.values == b)
        a = Aall[sel][np.isfinite(Aall[sel])]
        if a.size < 1000:
            continue
        nzb = a[np.abs(a) >= ZERO]
        por_b.append({"bandeira": b, "pct_sem_mudanca": float((np.abs(a) < ZERO).mean() * 100),
                      "mudanca_abs_media_pct": float(np.mean(np.abs(pct(nzb)))), "n": int(a.size)})
    return {"n_obs": int(arr.size), "pct_sem_mudanca": float(zero.mean() * 100),
            "pct_altas_entre_mudancas": float(len(ups) / len(nz) * 100),
            "alta_media_pct": float(pct(ups).mean()), "queda_media_pct": float(pct(downs).mean()),
            "alta_mediana_pct": float(np.median(pct(ups))), "queda_mediana_pct": float(np.median(pct(downs))),
            "welch_t": float(t), "welch_p": float(p),
            "hist": {"bins": bins[:-1].round(2).tolist(), "n": cnt.tolist()}, "por_bandeira": por_b}


# ---------------------------------------------------------------- D: convergência entre UFs
def d_convergencia(pw, postos):
    import statsmodels.api as sm
    W = matriz(pw, "GASOLINA")
    uf = postos.set_index("posto_id")["uf"].reindex(W.index)
    n = W.groupby(uf.values).count()
    L = W.groupby(uf.values).mean().where(n >= MIN_OBS_SEMANA)
    ufs = [u for u in L.index if (uf == u).sum() >= MIN_POSTOS_UF]
    L = L.loc[ufs]
    cv = (L.std(axis=0) / L.mean(axis=0)).dropna()
    cvr = regular(cv)
    anos = (cvr.index - cvr.index[0]).days / 365.25
    m = sm.OLS(cvr.values, sm.add_constant(anos)).fit(cov_type="HAC", cov_kwds={"maxlags": 8})
    f8, l8 = L.iloc[:, :8].mean(axis=1), L.iloc[:, -8:].mean(axis=1)
    g, x = np.log(l8 / f8), np.log(f8)
    b = sm.OLS(g.values, sm.add_constant(x.values)).fit()
    return {"labels": [rotulo(d) for d in cvr.index], "cv_pct": (cvr * 100).round(3).tolist(),
            "cv_inclinacao_pp_ano": float(m.params[1] * 100), "cv_p": float(m.pvalues[1]),
            "beta": float(b.params[1]), "beta_p": float(b.pvalues[1]), "beta_r2": float(b.rsquared),
            "pontos": [[u, float(f8[u]), float(l8[u]), float(g[u] * 100)] for u in ufs],
            "janela": [rotulo(L.columns[0]), rotulo(L.columns[7]), rotulo(L.columns[-8]), rotulo(L.columns[-1])]}


# ---------------------------------------------------------------- E: difusão (quem lidera o preço)
def e_difusao(pw, postos):
    W = matriz(pw, "GASOLINA")
    D = variacoes(W)
    uf = postos.set_index("posto_id")["uf"].reindex(W.index).values
    S, N = D.groupby(uf).sum(), D.groupby(uf).count()
    totS, totN = S.sum(), N.sum()
    lags = list(range(-4, 5))
    full = pd.date_range(D.columns[1], D.columns[-1], freq="7D")
    linhas, lider = [], []
    for u in S.index:
        if (uf == u).sum() < MIN_POSTOS_UF:
            continue
        du = (S.loc[u] / N.loc[u]).where(N.loc[u] >= MIN_OBS_SEMANA).reindex(full)
        ex = ((totS - S.loc[u]) / (totN - N.loc[u])).reindex(full)
        c = [du.corr(ex.shift(-k)) for k in lags]   # k>0: UF se move antes do resto do país
        linhas.append((u, c))
    linhas = [(u, c) for u, c in linhas if np.isfinite(c).any()]
    for u, c in linhas:
        i = int(np.nanargmax(c))
        lider.append({"uf": u, "lag_melhor": lags[i], "corr_melhor": float(c[i]), "corr_0": float(c[4])})
    linhas.sort(key=lambda t: (-lags[int(np.nanargmax(t[1]))], -np.nanmax(t[1])))
    return {"lags": lags, "ufs": [u for u, _ in linhas], "mat": [[float(v) for v in c] for _, c in linhas],
            "lideres": sorted(lider, key=lambda d: (-d["lag_melhor"], -d["corr_melhor"]))}


# ---------------------------------------------------------------- F: etanol x gasolina
def f_etanol(pw, postos):
    from statsmodels.tsa.stattools import coint
    import statsmodels.api as sm
    G, E = matriz(pw, "GASOLINA"), matriz(pw, "ETANOL")
    sem = G.columns.intersection(E.columns)
    uf_g = postos.set_index("posto_id")["uf"].reindex(G.index).values
    uf_e = postos.set_index("posto_id")["uf"].reindex(E.index).values
    Gm = G[sem].groupby(uf_g).mean()
    Em = E[sem].groupby(uf_e).mean()
    cnt = G[sem].groupby(uf_g).count()
    ufs = [u for u in Gm.index.intersection(Em.index) if (uf_g == u).sum() >= MIN_POSTOS_UF]
    razao = (Em.loc[ufs] / Gm.loc[ufs]).where(cnt.loc[ufs] >= MIN_OBS_SEMANA)
    tab = []
    for u in ufs:
        r = razao.loc[u].dropna()
        if len(r) < 60:
            continue
        x, y = r.values[:-1], r.values[1:]
        m = sm.OLS(y, sm.add_constant(x)).fit()
        phi = m.params[1]
        meia = float(np.log(0.5) / np.log(phi)) if 0 < phi < 1 else None
        try:
            pc = float(coint(np.log(Gm.loc[u, r.index]), np.log(Em.loc[u, r.index]))[1])
        except Exception:
            pc = None
        tab.append({"uf": u, "razao_media": float(r.mean()), "pct_abaixo_70": float((r <= 0.7).mean() * 100),
                    "phi": float(phi), "meia_vida_sem": meia, "p_coint": pc, "semanas": int(len(r))})
    tab.sort(key=lambda d: d["razao_media"])
    q = razao.T.groupby(razao.columns.to_period("Q")).mean()
    ordem = [d["uf"] for d in tab]
    return {"tabela": tab, "heat": {"ufs": ordem, "trim": [str(p) for p in q.index],
                                    "mat": [[float(q.loc[t, u]) if np.isfinite(q.loc[t, u]) else None for t in q.index]
                                            for u in ordem]}}


# ---------------------------------------------------------------- G: share de bandeiras
def g_bandeiras(pw, postos, nome_b):
    g = pw.loc[pw["cat"] == "GASOLINA", ["posto_id", "semana"]].drop_duplicates()
    g = g.merge(postos[["posto_id", "bandeira"]], on="posto_id", how="left")
    g["bandeira"] = g["bandeira"].fillna("N/D").map(lambda b: nome_b(b) if b != "N/D" else b)
    g["tri"] = g["semana"].dt.to_period("Q")
    c = g.groupby(["tri", "bandeira"])["posto_id"].nunique().unstack(fill_value=0)
    top = c.sum().sort_values(ascending=False).head(6).index.tolist()
    outras = c.drop(columns=top).sum(axis=1)
    c = c[top].assign(Outras=outras)
    share = c.div(c.sum(axis=1), axis=0) * 100
    return {"trim": [str(p) for p in share.index], "series": {k: share[k].round(2).tolist() for k in share.columns},
            "postos_trim": c.sum(axis=1).astype(int).tolist()}


# ---------------------------------------------------------------- H: previsão com backtest
def h_previsao(pw, horizonte=8, h_bt=4, n_orig=26):
    from statsmodels.tsa.arima.model import ARIMA
    W = matriz(pw, "GASOLINA")
    _, _, rs, _ = indice_encadeado(W)
    s = regular(rs)
    y = np.log(s.values)
    T = len(y)
    if T < 80:
        raise ValueError(f"série curta para previsão ({T} semanas)")
    melhor = None
    for p in range(3):
        for q in range(3):
            for tr in ("n", "t"):
                try:
                    r = ARIMA(y, order=(p, 1, q), trend=tr).fit()
                    if melhor is None or r.aic < melhor[0]:
                        melhor = (r.aic, (p, 1, q), tr)
                except Exception:
                    pass
    _, ordem, tr = melhor
    erros = {"modelo": [[] for _ in range(h_bt)], "ingenuo": [[] for _ in range(h_bt)], "deriva": [[] for _ in range(h_bt)]}
    for end in range(T - h_bt - n_orig + 1, T - h_bt + 1):
        tr_y = y[:end]
        try:
            fc = ARIMA(tr_y, order=ordem, trend=tr).fit().forecast(h_bt)
        except Exception:
            continue
        real = np.exp(y[end:end + h_bt])
        drift = np.mean(np.diff(tr_y))
        for h in range(h_bt):
            e = lambda pred: abs(np.exp(pred) - real[h]) / real[h] * 100
            erros["modelo"][h].append(e(fc[h]))
            erros["ingenuo"][h].append(e(tr_y[-1]))
            erros["deriva"][h].append(e(tr_y[-1] + (h + 1) * drift))
    mae = {k: [float(np.mean(v)) for v in vs] for k, vs in erros.items()}
    d1 = np.array(erros["ingenuo"][0]) - np.array(erros["modelo"][0])
    dm_p = float(stats.ttest_1samp(d1, 0).pvalue) if len(d1) > 3 else None
    res = ARIMA(y, order=ordem, trend=tr).fit()
    f = res.get_forecast(horizonte)
    m = np.exp(f.predicted_mean)
    ci80, ci95 = np.exp(f.conf_int(alpha=0.2)), np.exp(f.conf_int(alpha=0.05))
    datas = [s.index[-1] + pd.Timedelta(days=7 * (i + 1)) for i in range(horizonte)]
    hist = 52
    return {"modelo": f"ARIMA{ordem}" + (" com deriva" if tr == "t" else ""),
            "hist_labels": [rotulo(d) for d in s.index[-hist:]], "hist": s.values[-hist:].round(3).tolist(),
            "fc_labels": [rotulo(d) for d in datas], "fc": m.round(3).tolist(),
            "lo80": ci80[:, 0].round(3).tolist(), "hi80": ci80[:, 1].round(3).tolist(),
            "lo95": ci95[:, 0].round(3).tolist(), "hi95": ci95[:, 1].round(3).tolist(),
            "backtest": {"horizontes": list(range(1, h_bt + 1)), "mae_pct": mae, "origens": n_orig, "dm_p_h1": dm_p}}


# ---------------------------------------------------------------- orquestração
def analisar(pw: pd.DataFrame, postos: pd.DataFrame, nome_b=lambda b: b.title()) -> dict:
    etapas = [("indice", lambda: a_indice(pw)), ("stl", lambda: b_stl(pw)),
              ("rigidez", lambda: c_rigidez(pw, postos)), ("convergencia", lambda: d_convergencia(pw, postos)),
              ("difusao", lambda: e_difusao(pw, postos)), ("etanol", lambda: f_etanol(pw, postos)),
              ("bandeiras", lambda: g_bandeiras(pw, postos, nome_b)), ("previsao", lambda: h_previsao(pw))]
    out, erros = {}, {}
    for nome, fn in etapas:
        t0 = datetime.now()
        try:
            out[nome] = fn()
            print(f"  [ok] {nome} ({(datetime.now() - t0).total_seconds():.1f}s)")
        except Exception as e:
            erros[nome] = f"{type(e).__name__}: {e}"
            print(f"  [ERRO] {nome}: {erros[nome]}")
            traceback.print_exc(limit=2)
    out["erros"] = erros
    out["meta"] = {"gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
                   "semanas": int(pw["semana"].nunique()), "postos": int(pw["posto_id"].nunique()),
                   "linhas": int(len(pw))}
    return limpar(out)


def carregar(conn):
    q_pw = """
        SELECT f.posto_id, date_trunc('week', t.data_coleta)::date AS semana, CASE WHEN c.produto_raw = 'GASOLINA' THEN 'GASOLINA' WHEN c.categoria IN ('ETANOL','DIESEL') THEN c.categoria END AS cat,
               AVG(f.valor_venda)::float4 AS preco
        FROM anp.fact_preco f
        JOIN anp.dim_tempo t USING (tempo_id)
        JOIN anp.dim_combustivel c USING (combustivel_id)
        WHERE (c.produto_raw = 'GASOLINA' OR c.categoria IN ('ETANOL','DIESEL')) AND f.valor_venda BETWEEN 1 AND 20
        GROUP BY 1, 2, 3"""
    q_postos = """
        SELECT p.posto_id, p.bandeira, m.estado_sigla AS uf
        FROM anp.dim_posto p JOIN anp.dim_municipio m USING (municipio_id)"""
    print("Lendo preços semanais por posto (pode levar alguns minutos)...")
    partes = [c for c in pd.read_sql_query(q_pw, conn, chunksize=500_000)]
    pw = pd.concat(partes, ignore_index=True)
    pw["semana"] = pd.to_datetime(pw["semana"])
    pw["cat"] = pw["cat"].astype("category")
    postos = pd.read_sql_query(q_postos, conn)
    print(f"  {len(pw):,} linhas posto-semana-combustível; {postos.shape[0]:,} postos")
    return pw, postos


def main():
    from gerar_painel_html import conectar, bandeira
    conn = conectar()
    try:
        pw, postos = carregar(conn)
    finally:
        conn.close()
    print("Rodando análises...")
    res = analisar(pw, postos, nome_b=bandeira)
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / "analises.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print(f"\nGravado {SAIDA / 'analises.json'}; erros: {res['erros'] or 'nenhum'}")


if __name__ == "__main__":
    main()
