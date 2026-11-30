#!/usr/bin/env python3
"""Coletor da aba Inteligência de mercado. Uso: python3 coletor.py <pasta_saida>
Só biblioteca padrão. Cada bloco é independente: se uma fonte falhar, os outros seguem e o erro vai para mi_status.json."""
import bisect, sys, os, json, csv, io, math, time, statistics as st, urllib.request, datetime as dt, traceback
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import placar, cone, toques

OUT = sys.argv[1] if len(sys.argv) > 1 else "saida"
os.makedirs(OUT, exist_ok=True)
BRT = ZoneInfo("America/Sao_Paulo")
NOW = dt.datetime.now(BRT)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9"}
STATUS = []
TIMEOUT_REQ = 15          # segundos por requisição
LIMITE_TOTAL = 4 * 60     # segundos para a coleta inteira
FIM = time.monotonic() + LIMITE_TOTAL

class Estourou(TimeoutError): pass

def restante():
    return FIM - time.monotonic()

def get(url, headers=None, timeout=TIMEOUT_REQ):
    """Baixa a URL com no máximo `timeout` s por requisição (conexão + leitura) e sem passar do limite total."""
    if restante() <= 0: raise Estourou("limite total de 4 min atingido")
    fim = time.monotonic() + min(timeout, restante())
    h = dict(UA); h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=max(1, fim - time.monotonic())) as r:
        partes = []
        while True:
            if time.monotonic() > fim: raise TimeoutError(f"sem resposta completa em {timeout}s: {url[:80]}")
            b = r.read1(65536)
            if not b: break
            partes.append(b)
        return b"".join(partes)

def bloco(nome):
    def deco(fn):
        def run(*a):
            if restante() <= 0:
                STATUS.append({"bloco": nome, "ok": False, "msg": "pulado: limite total de 4 min atingido (mantidos os dados anteriores)"})
                return None
            try:
                r = fn(*a)
                STATUS.append({"bloco": nome, "ok": True, "msg": ""})
                return r
            except Exception as e:
                STATUS.append({"bloco": nome, "ok": False, "msg": (type(e).__name__ + ": " + str(e))[:270] + " (mantidos os dados anteriores)"})
                traceback.print_exc()
                return None
        return run
    return deco

def ler(n):
    p = os.path.join(OUT, n); return json.load(open(p)) if os.path.exists(p) else []

def save(name, rows):
    if not rows: return
    with open(os.path.join(OUT, name), "w") as f:
        json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))

def rnd(x, n=4):
    return None if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))) else round(x, n)

# ---------------------------------------------------------------- ativos
ATIVOS = {  # nome: (yahoo, casas)
    "EURUSD": ("EURUSD=X", 5), "GBPUSD": ("GBPUSD=X", 5), "USDJPY": ("JPY=X", 3), "USDCHF": ("CHF=X", 5),
    "XAUUSD": ("GC=F", 2), "NAS100": ("^NDX", 1),
}
FATORES_Y = {"DXY": "DX-Y.NYB", "WTI": "CL=F", "Brent": "BZ=F", "VIX": "^VIX", "Crédito HY (HYG)": "HYG", "Gás natural": "NG=F",
            "VIX 3 meses": "^VIX3M", "MOVE (vol. de Treasuries)": "^MOVE"}
FRED = {"US2Y": "DGS2", "US10Y": "DGS10", "Juro real 10a": "DFII10", "Curva 2s10s": "T10Y2Y", "Spread HY": "BAMLH0A0HYM2",
        "Dólar amplo Fed": "DTWEXBGS", "Fed funds": "DFF", "SOFR": "SOFR", "Infl. implícita 10a": "T10YIE",
        "Balanço Fed": "WALCL", "TGA": "WTREGEN", "RRP": "RRPONTSYD"}

def yahoo(sym, anos=21):
    p2 = int(NOW.timestamp()) + 86400; p1 = p2 - int(anos * 365.25 * 86400)
    j = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1={p1}&period2={p2}&interval=1d&includeAdjustedClose=false"))
    r = j["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    out = {}
    for t, o, h, l, c in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]):
        if c is None: continue
        d = dt.datetime.fromtimestamp(t, ZoneInfo(r["meta"].get("exchangeTimezoneName", "UTC"))).date()
        out[d] = (o, h, l, c)
    return dict(sorted(out.items()))

def fred(ids, start):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={','.join(ids)}&cosd={start}"
    raw = get(url, {"User-Agent": "curl/8.5"}, timeout=30).decode()   # o FRED trava com User-Agent de navegador
    rd = csv.reader(io.StringIO(raw)); head = next(rd)
    res = {i: {} for i in ids}
    for row in rd:
        d = dt.date.fromisoformat(row[0])
        for i, v in zip(head[1:], row[1:]):
            if v not in ("", "."): res[i][d] = float(v)
    return res

import urllib.parse

def bund2y(start, prazo="R02XX"):
    url = (f"https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZAR.ZI.EUR.S1311.B.A604.{prazo}.R.A.A._Z._Z.A"
           f"?format=csv&startPeriod={start}&lang=en")
    txt = get(url, {"Accept": "text/csv"}).decode("utf-8", "replace")
    out = {}
    for line in txt.splitlines():
        p = [x.strip().strip('"') for x in line.replace(";", ",").split(",")]
        if len(p) >= 2 and len(p[0]) == 10 and p[0][4] == "-":
            try: out[dt.date.fromisoformat(p[0])] = float(p[1])
            except ValueError: pass
    if not out: raise ValueError("Bundesbank sem dados")
    return out

# ---------------------------------------------------------------- utilidades
def closes(s): return {d: v[3] for d, v in s.items()}
def last(s, n=0):
    ks = sorted(s); return s[ks[-1 - n]] if len(ks) > n else None
def chg(s, n, pct=True):
    ks = sorted(s)
    if len(ks) <= n: return None
    a, b = s[ks[-1 - n]], s[ks[-1]]
    return (b / a - 1) * 100 if pct else b - a
def pctil(s, days=365):
    ks = sorted(s); lim = ks[-1] - dt.timedelta(days=days)
    v = [s[k] for k in ks if k >= lim]
    return 100 * sum(1 for x in v if x <= v[-1]) / len(v) if v else None
def corr(a, b):
    if len(a) < 5: return None
    try: return st.correlation(a, b)
    except Exception: return None
def rets(s, pct=True):
    ks = sorted(s); return {ks[i]: ((s[ks[i]] / s[ks[i-1]] - 1) if pct else (s[ks[i]] - s[ks[i-1]])) for i in range(1, len(ks))}

# ---------------------------------------------------------------- Goldbach (mesma regra do painel)
GB = [0,3,7,11,14,17,23,29,35,41,44,47,50,53,56,59,65,71,77,83,89,97,100]; DIAS = [1,3,7,11,14,17,23,29]
ANC = {1:8,2:7,3:6,4:5,5:4,6:3,7:2,8:1,9:9,10:8,11:7,12:6}
def _off(d): return d.weekday() >= 5 or (d.month, d.day) in ((12, 25), (1, 1))
def _info(d): return d.day in DIAS or d.month in GB or d.day + d.month in GB or abs(d.day - d.month) in GB or (d.year % 100 + d.month + d.day) in GB
def _anc(y, m):
    a = dt.date(y, m, ANC[m]); return a + dt.timedelta(2 if a.weekday() == 5 else 1 if a.weekday() == 6 else 0)
def goldbach(d):
    g = _info(d); k = d - dt.timedelta(1)
    while _off(k):
        g = g or _info(k); k -= dt.timedelta(1)
    a = _anc(d.year, d.month)
    if d < a: a = _anc(d.year - 1 if d.month == 1 else d.year, 12 if d.month == 1 else d.month - 1)
    rel = (d - a).days + 1
    return g, (rel == 1 or rel in DIAS)

# ---------------------------------------------------------------- coleta
P, F, FR, DE = {}, {}, {}, {}

# ouro: o Yahoo só tem o FUTURO (GC=F). O painel usa XAUUSD à vista (Vantage) → tudo do ouro vai para o à vista:
# fator = à vista ÷ futuro ativo, pelo custo de carregar medido entre o futuro ativo e o seguinte (ln(F2/F1) ÷ prazo).
SPOT = {"fator": 1.0, "base_usd": 0.0, "como": "sem conversão"}
def spot_ouro(gc):
    hoje = NOW.date(); meses = [2, 4, 6, 8, 10, 12]; cod = {2: "G", 4: "J", 6: "M", 8: "Q", 10: "V", 12: "Z"}
    cands = []
    for a in (hoje.year, hoje.year + 1):
        for m in meses:
            ent = dt.date(a, m, 26)   # entrega ~fim do mês (último dia de negociação ≈ 3º dia útil antes do fim)
            if ent > hoje and len(cands) < 4: cands.append((ent, f"GC{cod[m]}{str(a)[2:]}.CMX"))
    px = []
    for ent, sym in cands:
        try:
            j = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=1d&interval=5m"))["chart"]["result"][0]
            v = j["meta"].get("regularMarketPrice")
            if v: px.append((ent, sym, float(v)))
        except Exception: pass
    ativo = min((x for x in px if abs(x[2] / gc - 1) < 0.002), key=lambda x: abs(x[2] - gc), default=None)   # qual contrato é o GC=F agora
    if ativo:
        prox = next((x for x in px if x[0] > ativo[0]), None)
        if prox:
            r = math.log(prox[2] / ativo[2]) / ((prox[0] - ativo[0]).days / 365)
            if 0 < r < 0.12:
                f = math.exp(-r * max((ativo[0] - hoje).days, 0) / 365)
                if 0.97 < f <= 1: return f, f"{ativo[1]}→{prox[1]}, carrego {r*100:.2f}%/ano"
    try: r13 = next(x["valor"] for x in ler("mi_dolar.json") if x["serie"].startswith("EUA 13")) / 100
    except Exception: r13 = 0.04
    STATUS.append({"bloco": "Ouro à vista", "ok": False, "msg": "fator pelos futuros falhou; usando juro de 13 semanas (reserva)"})
    ent = next((e for e, _ in cands), hoje + dt.timedelta(days=60))
    return math.exp(-r13 * (ent - hoje).days / 365), "reserva: juro 13 sem."

REGUA = {"contrato": "GCG27", "base": 27.6, "medido": dt.date(2026, 11, 25), "vence": dt.date(2027, 2, 24)}
def base_vantage(dia):
    """US$ a descontar do GC=F para chegar no XAUUSD da Vantage: encolhe em linha reta até o vencimento do contrato medido."""
    return round(REGUA["base"] * max((REGUA["vence"] - dia).days, 0) / (REGUA["vence"] - REGUA["medido"]).days, 1)

ABERTURA_CONFERIDA = {("XAUUSD", dt.date(2026, 11, 30)): 3657.98}   # dia da sessão: abertura 18h00 NY lida no XAUUSD da Vantage
def trocas_validas(rol, voltou):
    """Uma troca por contrato (a mais antiga: em 28/11 a mesma foi gravada 2 vezes e o ajuste dobrou) e nenhuma para o contrato
    ao qual o GC=F voltou (29/11: voltou ao dez.; ajustar criaria um salto falso)."""
    uma = {}
    for r in sorted(rol, key=lambda r: r["data"]): uma.setdefault(r["de"], r)
    return [r for k, r in uma.items() if k != voltou]

def barras_5m(sym):
    """Barras de 5 min dos últimos 5 dias {epoch: fechamento}. 5 dias porque com 1 dia o Yahoo vem VAZIO (sem "timestamp") com o
    mercado fechado: no domingo 29/11 19:55 isso derrubou a régua do intradiário. Tenta 2 vezes."""
    for vez in (1, 2):
        try:
            r = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=5d&interval=5m", timeout=10))["chart"]["result"][0]
            b = {t: v for t, v in zip(r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or []) if v}
            if b: return b
            raise ValueError(sym + " sem barras de 5 min")
        except Exception:
            if vez == 2: raise

def razao_gld(gld5, fut5, ate, n=78):
    """Razão ouro (Vantage) ÷ GLD pela mediana das últimas n barras de 5 min em comum (≈ 1 pregão). Devolve (razão, barras, oscilação)
    ou None com menos de 24 barras."""
    com = sorted(t for t in set(gld5) & set(fut5) if t <= ate)[-n:]
    if len(com) < 24: return None
    v = sorted((fut5[t] - base_vantage(dt.datetime.fromtimestamp(t, BRT).date())) / gld5[t] for t in com); m = st.median(v)
    return m, len(v), (v[3 * len(v) // 4] - v[len(v) // 4]) / m

def regua_intra(hj, gc_ult, antes):
    """Régua do INTRADIÁRIO = régua medida + diferença entre o GC=F de 5 min e o contrato da REGUA (mediana das 7 últimas barras em comum).
    Se a fonte falhar, repete a última diferença medida (até 4 dias, cobre o fim de semana) ou usa 0. NUNCA o fator da série diária,
    que pode ser de outro contrato (erro de cerca de US$ 29)."""
    try:
        g5, r5 = barras_5m("GC=F"), barras_5m(REGUA["contrato"] + ".CMX")
        comuns = sorted(set(g5) & set(r5))[-7:]
        if not comuns: raise ValueError("sem barras em comum")
        dif = st.median(g5[t] - r5[t] for t in comuns); dif = 0.0 if abs(dif) < 3 else dif   # < US$ 3 = mesmo contrato
        ref, em, msg = g5[comuns[-1]], NOW.strftime("%Y-%m-%d %H:%M"), None
    except Exception as e:
        try: velho = (NOW.replace(tzinfo=None) - dt.datetime.strptime(antes["intra_em"], "%Y-%m-%d %H:%M")).days >= 4
        except Exception: velho = True
        dif = 0.0 if velho else antes.get("intra_dif", 0.0)
        ref, em = gc_ult, None if velho else antes["intra_em"]
        msg = ("fonte falhou (" + str(e)[:80] + "); " + ("sem medida recente, usando a régua datada" if velho else "mantida a medida de " + em))
    bi = round(base_vantage(hj) + dif, 1)
    SPOT.update({"fator_intra": 1 - bi / ref, "base_intra": bi, "intra_dif": round(dif, 2), "intra_em": em,
                 "intra_contrato": REGUA["contrato"] if dif == 0 else "outro (dif. US$ %.1f)" % dif})
    if msg: STATUS.append({"bloco": "Ouro: intradiário", "ok": em is not None, "msg": msg})   # falha só aparece sem medida recente
    elif dif: STATUS.append({"bloco": "Ouro: intradiário", "ok": True, "msg": f"o GC=F de 5 min não é o {REGUA['contrato']} (dif. US$ {dif:.1f}); régua do intradiário US$ {bi}"})

@bloco("Preços (Yahoo)")
def b_precos():
    for k, (y, _) in ATIVOS.items(): P[k] = yahoo(y)
    # P3 (26/11/2026): nas moedas (=X) o Yahoo grava abertura e fechamento de cada barra diária como o preço do INÍCIO dela
    # (≈ 17h–19h NY da véspera); máx./mín. são do dia certo. Fechamento real do dia D = abertura da barra seguinte.
    # Medido: EURUSD × DXY 250 d +(-0,08) antes → -0,81 com o ajuste; vale desde ~2011 (antes os dados do Yahoo são misturados).
    # A última barra (ao vivo) já tem o preço de agora no fechamento.
    for k, (y, _) in ATIVOS.items():
        if not y.endswith("=X"): continue
        ds = sorted(P[k])
        P[k] = {d: (o, h, l, P[k][ds[i + 1]][0] if i + 1 < len(ds) and d >= dt.date(2011, 1, 1) and P[k][ds[i + 1]][0] else c)
                for i, (d, (o, h, l, c)) in enumerate((d, P[k][d]) for d in ds)}
    # ouro → à vista (mesmo fator em toda a série: retornos e % não mudam, só o nível)
    gc = closes(P["XAUUSD"]); gc_ult = gc[max(gc)]
    # O XAUUSD do usuário não é o à vista teórico (spot_ouro() fica só como referência): usa a régua medida no MT5.
    # RÉGUA MEDIDA (27/11/2026): contrato fev. (GCG27) − XAUUSD Vantage = US$ 27,6 no mesmo minuto (25/11 18:30 UTC). É custo de carregar:
    # encolhe até o vencimento do contrato. Remedir 1 vez por semana e a cada troca (atualizar REGUA aqui e as constantes do confere_opcoes.py).
    hj = NOW.astimezone(ZoneInfo("America/Sao_Paulo")).date()
    VANTAGE_USD = base_vantage(hj); CALIB = REGUA["medido"].strftime("%d/%m/%Y") + " (mesmo minuto, " + REGUA["contrato"] + ")"
    try:
        qm = closes(yahoo(REGUA["contrato"] + ".CMX", 1)); m_ult = qm[max(qm)]
        if abs(gc_ult - m_ult) > 8:   # o GC=F já é outro contrato: soma a diferença entre os dois até medir de novo
            VANTAGE_USD = round(VANTAGE_USD + gc_ult - m_ult, 1); CALIB += "; contrato trocou, ESTIMADO"
            STATUS.append({"bloco": "Ouro: régua da Vantage", "ok": False, "msg": "o GC=F trocou de contrato: medir a régua de novo no MT5"})
    except Exception as e: STATUS.append({"bloco": "Ouro: régua da Vantage", "ok": False, "msg": str(e)[:120]})
    if (hj - REGUA["medido"]).days > 7:
        STATUS.append({"bloco": "Ouro: régua da Vantage", "ok": False, "msg": f"medida há {(hj - REGUA['medido']).days} dias: medir de novo no MT5 (mesmo minuto do GC)"})
    voltou = None   # contrato antigo, quando o GC=F volta a ser ele
    try:
        hj = dt.date.today(); m = hj.month if hj.month % 2 == 0 and hj.day < 28 else (hj.month + 1 if hj.month % 2 else hj.month + 2)
        y = hj.year + (m - 1) // 12; m = (m - 1) % 12 + 1
        fr = f"GC{['G','J','M','Q','V','Z'][m // 2 - 1]}{str(y)[2:]}.CMX"
        qf = closes(yahoo(fr, 1)); fr_ult = qf[max(qf)]
        if abs(gc_ult - fr_ult) <= 8: voltou = fr
        else:
            # P2 (26/11/2026): acha o dia em que o GC=F passou do mês perto para o seguinte e guarda a razão seguinte ÷ perto na véspera
            m2 = m + 2; y2 = y + (m2 - 1) // 12; m2 = (m2 - 1) % 12 + 1
            qn = closes(yahoo(f"GC{['G','J','M','Q','V','Z'][m2 // 2 - 1]}{str(y2)[2:]}.CMX", 1))
            ds = [d for d in sorted(gc)[-15:] if d in qf and d in qn]
            velho = [d for d in ds if abs(gc[d] - qf[d]) < 0.5 and abs(gc[d] - qn[d]) >= 0.5]
            novo = [d for d in ds if abs(gc[d] - qn[d]) < 0.5 and (not velho or d > velho[-1])]
            if velho and novo:
                rol = ler("mi_rolagem.json")
                if not any(r["de"] == fr for r in rol):
                    d0 = velho[-1]; rol.append({"data": novo[0].isoformat(), "de": fr, "razao": qn[d0] / qf[d0], "vespera": d0.isoformat(),
                                                "perto": qf[d0], "seguinte": qn[d0]})
                    save("mi_rolagem.json", rol)
    except Exception as e: STATUS.append({"bloco": "Ouro: contrato da Vantage", "ok": False, "msg": str(e)[:120]})
    # P2: série do ouro ajustada por contrato (sem o salto da troca): tudo antes de cada troca × razão seguinte ÷ perto.
    # Só as trocas desde 26/11/2026 (o Yahoo não guarda contratos vencidos); as antigas seguem com o salto (~0,6% cada 2 meses).
    for r in trocas_validas(ler("mi_rolagem.json"), voltou):
        dr = dt.date.fromisoformat(r["data"])
        P["XAUUSD"] = {d: tuple(v * r["razao"] if v is not None and d < dr else v for v in ohlc) for d, ohlc in P["XAUUSD"].items()}
    gc = closes(P["XAUUSD"])
    f_teor, como = spot_ouro(gc_ult); f = 1 - VANTAGE_USD / gc_ult
    SPOT.update({"fator": f, "base_usd": VANTAGE_USD, "calibrado": CALIB, "teorico_base_usd": round(gc_ult * (1 - f_teor), 1), "como": f"régua da Vantage (futuro − US$ {VANTAGE_USD:.1f}); " + como})
    P["XAUUSD"] = {d: tuple(v * f if v is not None else None for v in ohlc) for d, ohlc in P["XAUUSD"].items()}
    # 29/11/2026: o Yahoo mistura contratos no GC=F: a barra diária ao vivo era o dez. (3.639,6) e o 5 min / 1 h o fev. (3.668,5), e a régua
    # "estimada" da série diária (−2,5) era aplicada também ao intradiário e às opções da CME (níveis US$ 29 fora). Agora o INTRADIÁRIO tem
    # fator próprio: régua medida (contrato da REGUA) + a diferença entre o GC=F de 5 min e o contrato da REGUA no mesmo instante.
    antes = ler("mi_geral.json")
    regua_intra(hj, gc_ult, antes[0].get("ouro_spot", {}) if antes else {})
    for k, y in FATORES_Y.items():
        try: F[k] = closes(yahoo(y, 5))
        except Exception as e: STATUS.append({"bloco": "Yahoo: " + k, "ok": False, "msg": str(e)[:200]})

@bloco("Treasuries (Tesouro dos EUA)")
def b_tsy():
    for kind, cols in (("daily_treasury_yield_curve", {"2 Yr": "US2Y", "10 Yr": "US10Y"}), ("daily_treasury_real_yield_curve", {"10 YR": "Juro real 10a"})):
        for y in range(NOW.year - 4, NOW.year + 1):
            raw = get(f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type={kind}&field_tdr_date_value={y}&page&_format=csv").decode()
            for r in csv.DictReader(io.StringIO(raw)):
                d = dt.datetime.strptime(r["Date"], "%m/%d/%Y").date()
                for c, k in cols.items():
                    if r.get(c): FR.setdefault(k, {})[d] = float(r[c])
    FR["Curva 2s10s"] = {d: FR["US10Y"][d] - FR["US2Y"][d] for d in FR["US10Y"] if d in FR["US2Y"]}
    FR["Infl. implícita 10a"] = {d: FR["US10Y"][d] - FR["Juro real 10a"][d] for d in FR["Juro real 10a"] if d in FR["US10Y"]}

@bloco("Liquidez (Tesouro e Fed de NY)")
def b_liq():
    ini = (NOW.date() - dt.timedelta(days=3 * 366)).isoformat()
    # 27/11/2026: o Tesouro (fiscaldata) passou a demorar > 15 s / dar 504 com 3 anos de uma vez e derrubava o bloco inteiro (RRP, SOFR e
    # Fed funds juntos). Agora o TGA tem reserva no FRED (WTREGEN, semanal, milhões) e uma falha dele não derruba as séries do Fed de NY.
    tga = {}
    try:
        js = json.loads(get("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/operating_cash_balance"
                            f"?fields=record_date,account_type,open_today_bal&filter=record_date:gte:{ini}&page%5Bsize%5D=10000", timeout=25))
        for r in js["data"]:
            if "TGA" in r["account_type"] and "Opening" in r["account_type"] and r["open_today_bal"] not in (None, "null"):
                tga[dt.date.fromisoformat(r["record_date"])] = float(r["open_today_bal"]) / 1000
    except Exception as e:
        try:
            tga = {d: v / 1000 for d, v in fred(["WTREGEN"], ini)["WTREGEN"].items()}
            STATUS.append({"bloco": "Liquidez: TGA", "ok": True, "msg": "Tesouro não respondeu (" + str(e)[:60] + "); TGA semanal pelo FRED"})
        except Exception as e2: STATUS.append({"bloco": "Liquidez: TGA", "ok": False, "msg": "Tesouro e FRED falharam: " + str(e2)[:80]})
    if tga: FR["TGA"] = tga
    rrp = {}
    for o in json.loads(get(f"https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json?startDate={ini}"))["repo"]["operations"]:
        d = dt.date.fromisoformat(o["operationDate"]); rrp[d] = rrp.get(d, 0) + float(o.get("totalAmtAccepted") or 0) / 1e9
    FR["RRP"] = rrp
    for k, p in (("SOFR", "secured/sofr"), ("Fed funds", "unsecured/effr")):
        FR[k] = {dt.date.fromisoformat(r["effectiveDate"]): float(r["percentRate"]) for r in json.loads(get(f"https://markets.newyorkfed.org/api/rates/{p}/search.json?startDate={ini}"))["refRates"]}

@bloco("Bund 2 anos (Bundesbank)")
def b_bund():
    DE.update(bund2y((NOW.date() - dt.timedelta(days=5 * 366)).isoformat()))

@bloco("Balanço do Fed (FRED) e condições financeiras (Fed de Chicago)")
def b_fred():
    ini = (NOW.date() - dt.timedelta(days=3 * 366)).isoformat()
    FR["Balanço Fed"] = {d: v / 1000 for d, v in fred(["WALCL"], ini)["WALCL"].items()}   # milhões -> bilhões
    try: FR["Condições financeiras (NFCI)"] = fred(["NFCI"], ini)["NFCI"]   # FRED: semanal, em dia
    except Exception:   # reserva: arquivo do Fed de Chicago (às vezes desatualizado)
        txt = get("https://www.chicagofed.org/-/media/publications/nfci/nfci-data-series-csv.csv").decode("utf-8", "replace")
        nfci = {}
        for r in csv.DictReader(io.StringIO(txt)):
            try: d = dt.datetime.strptime(r["Friday_of_Week"].strip(), "%m/%d/%Y").date()
            except Exception: continue
            if d.isoformat() >= ini and r.get("NFCI"): nfci[d] = float(r["NFCI"])
        FR["Condições financeiras (NFCI)"] = nfci

b_precos(); b_tsy(); b_liq(); b_bund(); b_fred()

# liquidez líquida do Fed = balanço − TGA − RRP (bilhões; balanço semanal, repete o último valor)
if FR.get("Balanço Fed") and FR.get("TGA"):
    bal = sorted(FR["Balanço Fed"].items()); liq = {}
    for d in sorted(FR["TGA"]):
        v = [x for k, x in bal if k <= d]
        if v: liq[d] = v[-1] - FR["TGA"][d] - FR.get("RRP", {}).get(d, 0)
    FR["Liquidez líquida Fed"] = liq
if F.get("VIX") and F.get("VIX 3 meses"):
    F["VIX ÷ VIX 3 meses"] = {d: F["VIX"][d] / F["VIX 3 meses"][d] for d in F["VIX"] if F["VIX 3 meses"].get(d)}

# drenagem de liquidez (bilhões de US$): TGA + RRP (subindo = tira liquidez do mercado)
if FR.get("TGA") and FR.get("RRP"):
    FR["TGA + RRP"] = {d: FR["TGA"][d] + FR["RRP"].get(d, 0) for d in FR["TGA"]}
if FR.get("US2Y") and DE:
    FR["Spread 2a EUA−Alemanha"] = {d: FR["US2Y"][d] - DE[d] for d in FR["US2Y"] if d in DE}
    FR["Bund 2a"] = DE

# ---------------------------------------------------------------- macro (tabela + histórico 1 ano)
@bloco("Macro")
def b_macro():
    grupos = {"Juros": ["US2Y", "US10Y", "Juro real 10a", "Curva 2s10s", "Bund 2a", "Spread 2a EUA−Alemanha", "Fed funds", "SOFR", "Infl. implícita 10a"],
              "Dólar": ["DXY"], "Liquidez": ["Liquidez líquida Fed", "Balanço Fed", "TGA + RRP", "TGA", "RRP"],
              "Risco": ["VIX", "VIX ÷ VIX 3 meses", "MOVE (vol. de Treasuries)", "Condições financeiras (NFCI)", "Crédito HY (HYG)"], "Energia": ["WTI", "Brent", "Gás natural"]}
    pts = {"Condições financeiras (NFCI)", "VIX ÷ VIX 3 meses", "US2Y","US10Y","Juro real 10a","Curva 2s10s","Bund 2a","Spread 2a EUA−Alemanha","Fed funds","SOFR","Infl. implícita 10a"}
    rows, hist = [], []
    lim = NOW.date() - dt.timedelta(days=366)
    for g, ks in grupos.items():
        for k in ks:
            s = F.get(k) or FR.get(k)
            if not s: continue
            isp = k in pts
            d0 = max(s)
            ud = sorted(s)[-9:]
            semanal = len(ud) > 2 and st.median((b - a).days for a, b in zip(ud, ud[1:])) >= 5   # NFCI, balanço do Fed: 1 dado por semana
            n1, n5, n20 = (None, 1, 4) if semanal else (1, 5, 20)   # 5d = 1 semana, 20d = 4 semanas
            rows.append({"grupo": g, "serie": k, "data": d0.isoformat(), "valor": rnd(last(s), 3),
                         "var_1d": rnd(chg(s, n1, not isp), 3) if n1 else None, "var_5d": rnd(chg(s, n5, not isp), 3), "var_20d": rnd(chg(s, n20, not isp), 3),
                         "unidade_var": "p.p." if isp else "%", "pctil_1a": rnd(pctil(s), 0)})
            hist += [{"serie": k, "data": d.isoformat(), "valor": rnd(v, 4)} for d, v in sorted(s.items()) if d >= lim]
    # fonte que falhou ou foi pulada: mantém a linha e o histórico anteriores dessa série
    novas = {r["serie"] for r in rows}
    rows += [r for r in ler("mi_macro.json") if r.get("serie") not in novas]
    hist += [r for r in ler("mi_hist.json") if r.get("serie") not in novas]
    save("mi_macro.json", rows); save("mi_hist.json", hist)
b_macro()

def stt(v):
    n = len(v); m = st.mean(v); ac = 100 * sum(x > 0 for x in v) / n
    t = m / (st.stdev(v) / math.sqrt(n)) if n > 2 and st.stdev(v) > 0 else 0
    sinal = "alta" if ac >= 60 and t >= 2 else "baixa" if ac <= 40 and t <= -2 else "inconclusivo"   # só com significância (|t| >= 2)
    return {"media": rnd(m * 100, 3), "acerto": rnd(ac, 0), "n": n, "t": rnd(t, 2), "sinal": sinal}

# ---------------------------------------------------------------- resumo por ativo, sazonalidade, correlações, Goldbach
@bloco("Ativos, sazonalidade e correlações")
def b_ativos():
    resumo, saz, cor = [], [], []
    hoje = NOW.date()
    fat = {"DXY": (F.get("DXY"), True), "US2Y": (FR.get("US2Y"), False), "Juro real 10a": (FR.get("Juro real 10a"), False),
           "Spread 2a EUA−Alemanha": (FR.get("Spread 2a EUA−Alemanha"), False), "WTI": (F.get("WTI"), True), "VIX": (F.get("VIX"), True)}
    for k in ATIVOS: fat[k] = (closes(P[k]) if k in P else None, True)
    R = {k: rets(s, p) for k, (s, p) in fat.items() if s}
    for a, (sym, cs) in ATIVOS.items():
        if a not in P: continue
        s = P[a]; c = closes(s); ks = sorted(c)
        c20 = {d: v for d, v in c.items() if d >= hoje - dt.timedelta(days=20 * 366)}
        # sazonalidade mensal
        mens = {}
        for d, v in c20.items(): mens[(d.year, d.month)] = v
        mk = sorted(mens); mret = {mk[i]: mens[mk[i]] / mens[mk[i-1]] - 1 for i in range(1, len(mk))}
        JAN = (5, 10, 20)
        for m in range(1, 13):
            prs = sorted(((y, x) for (y, mm), x in mret.items() if mm == m and (y, mm) != (hoje.year, hoje.month)))
            for w in JAN:
                v = [x for y, x in prs if y >= hoje.year - w][-w:]   # exatamente w anos
                if v: saz.append({"ativo": a, "tipo": "mes", "janela": w, "chave": m, **stt(v)})
        dr = rets(c20)
        for w in JAN:
            drw = {d: x for d, x in dr.items() if d >= hoje - dt.timedelta(days=round(w * 365.25))}
            for wd in range(5):
                v = [x for d, x in drw.items() if d.weekday() == wd]
                if v: saz.append({"ativo": a, "tipo": "dia_semana", "janela": w, "chave": wd + 1, **stt(v)})
            for k in range(1, 6):
                v = [x for d, x in drw.items() if (d.day - 1) // 7 + 1 == k]
                if v: saz.append({"ativo": a, "tipo": "semana_mes", "janela": w, "chave": k, **stt(v)})
        # caminho do mês atual: média por janela + cada um dos últimos 5 anos + ano atual
        prof = {w: {} for w in JAN}; anos = sorted({y for (y, m) in mk if m == hoje.month and y < hoje.year})[-5:] + [hoje.year]
        for (y, m) in mk:
            if m != hoje.month: continue
            dd = sorted(d for d in c20 if d.year == y and d.month == m)
            prev = [d for d in c20 if d < dd[0]] if dd else []
            if not dd or not prev: continue
            base = c20[max(prev)]
            for i, d in enumerate(dd):
                v = (c20[d] / base - 1) * 100
                if y != hoje.year:
                    for w in JAN:
                        if y >= hoje.year - w: prof[w].setdefault(i + 1, []).append(v)
                if y in anos: saz.append({"ativo": a, "tipo": "perfil_ano", "chave": i + 1, "ano": y, "media": rnd(v, 3), "acerto": None, "n": 1})
        for w in JAN:
            for i, v in sorted(prof[w].items()):
                if len(v) >= max(3, w // 2): saz.append({"ativo": a, "tipo": "perfil_mes", "janela": w, "chave": i, "media": rnd(st.mean(v), 3), "acerto": None, "n": len(v)})
        # Goldbach: onde caem as máximas/mínimas semanais (últimos 10 anos)
        s10 = {d: v for d, v in s.items() if d >= hoje - dt.timedelta(days=3653) and d.weekday() < 5}
        sem = {}
        for d, v in s10.items(): sem.setdefault(d.isocalendar()[:2], []).append((d, v))
        tot = gbx = hpx = 0; base_g = base_h = 0; nd = 0
        for wk, lst in sem.items():
            if len(lst) < 4: continue
            dh = max(lst, key=lambda x: x[1][1])[0]; dl = min(lst, key=lambda x: x[1][2])[0]
            for d in (dh, dl):
                g, h = goldbach(d); tot += 1; gbx += g; hpx += h
            for d, _ in lst:
                g, h = goldbach(d); nd += 1; base_g += g; base_h += h
        # sweeps: o dia passa da máxima (mínima) dos 10 pregões anteriores e fecha de volta abaixo (acima), na metade oposta do candle
        ks10 = sorted(s10); sw = swg = swh = 0
        for i in range(10, len(ks10)):
            d = ks10[i]; _o, hi, lo, fe = s10[d]   # nomes próprios: c e h já são usados neste bloco
            if None in (hi, lo, fe) or hi <= lo: continue
            ph = max(s10[k][1] for k in ks10[i - 10:i]); pl = min(s10[k][2] for k in ks10[i - 10:i]); meio = (hi + lo) / 2
            if (hi > ph and fe < ph and fe < meio) or (lo < pl and fe > pl and fe > meio):
                g, hp = goldbach(d); sw += 1; swg += g; swh += hp
        gbr_sw = {"gb_sweep": rnd(100 * swg / sw, 1) if sw else None, "hp_sweep": rnd(100 * swh / sw, 1) if sw else None, "sweep_n": sw}
        gbr = {**gbr_sw, "gb_extremos": rnd(100 * gbx / tot, 1) if tot else None, "gb_base": rnd(100 * base_g / nd, 1) if nd else None,
               "hp_extremos": rnd(100 * hpx / tot, 1) if tot else None, "hp_base": rnd(100 * base_h / nd, 1) if nd else None}
        # correlações (retornos diários)
        ra = R.get(a, {})
        for fk, rf in R.items():
            if fk == a: continue
            for w in (20, 60, 250):
                ds = [d for d in sorted(ra) if d in rf][-w:]
                cor.append({"ativo": a, "fator": fk, "janela": w, "corr": rnd(corr([ra[d] for d in ds], [rf[d] for d in ds]), 2)})
        # valor justo por regressão (250 dias)
        vj = None
        drv = "Spread 2a EUA−Alemanha" if a == "EURUSD" else "Juro real 10a" if a == "XAUUSD" else "US2Y" if a in ("USDJPY", "USDCHF", "GBPUSD") else "Juro real 10a"
        x = fat.get(drv, (None,))[0]
        if x:
            ds = [d for d in ks if d in x][-250:]
            if len(ds) > 60:
                xs = [x[d] for d in ds]; ys = [c[d] for d in ds]
                sl, ic = st.linear_regression(xs, ys)
                res = [y - (sl * xx + ic) for xx, y in zip(xs, ys)]
                sd = st.pstdev(res); fv = sl * xs[-1] + ic
                dx20 = xs[-1] - xs[-21] if len(xs) > 21 else 0
                vj_imp = sl * dx20 / ys[-1] * 100
                vj = {"vj_imp20": rnd(vj_imp, 3), "vj_fator": drv, "vj_valor": rnd(fv, cs), "vj_desvio_pct": rnd((ys[-1] / fv - 1) * 100, 2), "vj_z": rnd(res[-1] / sd if sd else None, 2),
                      "vj_r2": rnd(st.correlation(xs, ys) ** 2, 2)}
        mes = [r for r in saz if r["ativo"] == a and r["tipo"] == "mes" and r["chave"] == hoje.month and r["janela"] == 20]
        mes10 = [r for r in saz if r["ativo"] == a and r["tipo"] == "mes" and r["chave"] == hoje.month and r["janela"] == 10]
        hi52 = max(v[1] for d, v in s.items() if d >= hoje - dt.timedelta(days=365)); lo52 = min(v[2] for d, v in s.items() if d >= hoje - dt.timedelta(days=365))
        ub = [s[d] for d in sorted(s) if s[d][1] and s[d][2]][-15:]   # amplitude real: inclui o salto desde o fechamento anterior
        atr = st.mean([max(v[1], p[3]) - min(v[2], p[3]) for p, v in zip(ub, ub[1:])])
        resumo.append({"ativo": a, "data": ks[-1].isoformat(), "preco": rnd(c[ks[-1]], cs), "var_1d": rnd(chg(c, 1), 2), "var_5d": rnd(chg(c, 5), 2),
                       "var_20d": rnd(chg(c, 20), 2), "var_ano": rnd((c[ks[-1]] / c[max(d for d in ks if d.year < hoje.year)] - 1) * 100, 2),
                       "max_52s": rnd(hi52, cs), "min_52s": rnd(lo52, cs), "atr14": rnd(atr, cs),
                       "saz_mes_media": mes[0]["media"] if mes else None, "saz_mes_acerto": mes[0]["acerto"] if mes else None, "saz_mes_n": mes[0]["n"] if mes else None,
                       "saz_mes_sinal": mes[0]["sinal"] if mes else None, "saz_mes_t": mes[0]["t"] if mes else None,
                       "saz_mes10_media": mes10[0]["media"] if mes10 else None, "saz_mes10_acerto": mes10[0]["acerto"] if mes10 else None, "saz_mes10_sinal": mes10[0]["sinal"] if mes10 else None,
                       **gbr, **(vj or {})})
    save("mi_ativos.json", resumo); save("mi_sazon.json", saz); save("mi_corr.json", cor)
b_ativos()

# ---------------------------------------------------------------- COT (CFTC)
COT = {"EURUSD": ("099741", "tff", 1), "GBPUSD": ("096742", "tff", 1), "USDJPY": ("097741", "tff", -1), "USDCHF": ("092741", "tff", -1),
       "XAUUSD": ("088691", "dis", 1), "NAS100": ("209742", "tff", 1)}
@bloco("COT (CFTC)")
def b_cot():
    rows = []
    for a, (code, kind, sg) in COT.items():
        ds = "gpe5-46if" if kind == "tff" else "72hh-3qpy"
        url = (f"https://publicreporting.cftc.gov/resource/{ds}.json?cftc_contract_market_code={code}"
               "&$order=report_date_as_yyyy_mm_dd%20DESC&$limit=160")
        js = json.loads(get(url))
        if not js: continue
        def n(r, k): return float(r.get(k) or 0)
        NR = ("nonrept_positions_long_all", "nonrept_positions_short_all")
        grupos = ([("Fundos alavancados (≈ hedge funds)", "especulativo", [("lev_money_positions_long", "lev_money_positions_short")]),
                   ("Gestores de ativos (institucional)", "institucional", [("asset_mgr_positions_long", "asset_mgr_positions_short")]),
                   ("Dealers (≈ commercials)", "commercial", [("dealer_positions_long_all", "dealer_positions_short_all")]),
                   ("Varejo (não reportáveis)", "varejo", [NR])] if kind == "tff" else
                  [("Managed money (≈ hedge funds)", "especulativo", [("m_money_positions_long_all", "m_money_positions_short_all")]),
                   ("Commercials (produtores + swap dealers)", "commercial", [("prod_merc_positions_long", "prod_merc_positions_short"), ("swap_positions_long_all", "swap__positions_short_all")]),
                   ("Varejo (não reportáveis)", "varejo", [NR])])
        js = list(reversed(js))
        for g, papel, pares in grupos:
            if pares[0][0] not in js[-1]: continue
            net = [sum(n(r, lk) - n(r, sk) for lk, sk in pares) for r in js]
            w = net[-156:]
            idx = 100 * (net[-1] - min(w)) / (max(w) - min(w)) if max(w) > min(w) else None
            rows.append({"ativo": a, "grupo": g, "papel": papel, "data": js[-1]["report_date_as_yyyy_mm_dd"][:10], "liquido": int(net[-1]),
                         "var_semana": int(net[-1] - net[-2]) if len(net) > 1 else None, "indice_3a": rnd(idx, 0),
                         "oi": int(n(js[-1], "open_interest_all")), "sinal_par": sg,
                         "hist": [[r["report_date_as_yyyy_mm_dd"][:10], int(v)] for r, v in zip(js[-104:], net[-104:])]})
    if not rows: raise ValueError("CFTC sem linhas")
    save("mi_cot.json", rows)
b_cot()

# ---------------------------------------------------------------- dólar e juros (intraday) + nowcast + CTA
@bloco("Dólar e juros (Yahoo, MOF Japão, FRED)")
def b_dolar():
    rows = []
    def ponto(nome, serie, unid, bps=True):
        ks = sorted(serie); v = serie[ks[-1]]
        d1 = v - serie[ks[-2]] if len(ks) > 1 else None; d5 = v - serie[ks[-6]] if len(ks) > 5 else None
        k = 100 if bps else 1
        rows.append({"serie": nome, "data": ks[-1].isoformat(), "valor": rnd(v, 3), "unid": unid,
                     "d1": rnd(d1 * k, 1) if d1 is not None else None, "d5": rnd(d5 * k, 1) if d5 is not None else None})
    us = {}
    for nome, sym, div in (("EUA 13 semanas", "^IRX", 1), ("EUA 5 anos", "^FVX", 1), ("EUA 10 anos", "^TNX", 1)):
        try: us[nome] = closes(yahoo(sym, 1)); ponto(nome, us[nome], "%")
        except Exception as e: STATUS.append({"bloco": "Yahoo: " + sym, "ok": False, "msg": str(e)[:120]})
    try:   # Fed Funds futuro do PRÓXIMO mês, contrato fixo (o ZQ=F do Yahoo troca de contrato e cria saltos falsos): juro implícito = 100 − preço
        mm = NOW.month % 12 + 1; aa = NOW.year + (NOW.month == 12); cod = "FGHJKMNQUVXZ"[mm - 1]
        zq = closes(yahoo(f"ZQ{cod}{aa % 100:02d}.CBT", 1)); imp = {d: 100 - v for d, v in zq.items()}
        ponto("Fed Funds implícito (" + ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][mm - 1] + f"/{aa % 100:02d})", imp, "%")
        ef = FR.get("Fed funds")
        if ef: rows[-1]["vs_efetivo_bps"] = rnd((imp[max(imp)] - ef[max(ef)]) * 100, 1)
    except Exception as e: STATUS.append({"bloco": "Yahoo: ZQ=F", "ok": False, "msg": str(e)[:120]})
    try:   # JGB 10 anos (Ministério das Finanças do Japão, diário)
        txt = get("https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv").decode("utf-8", "replace")
        lin = [l.split(",") for l in txt.splitlines() if l[:4].isdigit()]
        hd = next(l.split(",") for l in txt.splitlines() if l.lower().startswith("date"))
        i10 = [h.strip().upper() for h in hd].index("10Y")
        jgb = {}
        for l in lin[-400:]:
            try: jgb[dt.datetime.strptime(l[0].strip(), "%Y/%m/%d").date()] = float(l[i10])
            except Exception: pass
        ponto("Japão 10 anos (JGB)", jgb, "%")
        if us.get("EUA 10 anos"):
            u = us["EUA 10 anos"]; sp = {d: u[d] - jgb[d] for d in u if d in jgb}
            if sp: ponto("Diferencial 10a EUA − Japão", sp, "p.p.")
    except Exception as e: STATUS.append({"bloco": "MOF Japão (JGB)", "ok": False, "msg": str(e)[:120]})
    try:   # Bund 10 anos (Bundesbank, diário) e diferencial EUA − Alemanha (mede o euro)
        b10 = bund2y((NOW.date() - dt.timedelta(days=400)).isoformat(), "R10XX")
        ponto("Alemanha 10 anos (Bund)", b10, "%")
        if us.get("EUA 10 anos"):
            u = us["EUA 10 anos"]; sp = {d: u[d] - b10[d] for d in u if d in b10}
            if sp: ponto("Diferencial 10a EUA − Alemanha", sp, "p.p.")
    except Exception as e: STATUS.append({"bloco": "Bundesbank (Bund 10a)", "ok": False, "msg": str(e)[:120]})
    try:   # GDPNow (Fed de Atlanta): previsão do PIB do trimestre, atualizada a cada dado novo
        g = fred(["GDPNOW"], (NOW.date() - dt.timedelta(days=200)).isoformat())["GDPNOW"]
        if g: ponto("GDPNow (PIB EUA, trimestre atual)", g, "% anualizado", bps=False); rows[-1]["d1"] = rows[-1]["d5"] = None   # série por trimestre: variação diária não se aplica
    except Exception as e: STATUS.append({"bloco": "FRED: GDPNOW", "ok": False, "msg": str(e)[:120]})
    if not rows: raise ValueError("nenhuma série de dólar/juros")
    save("mi_dolar.json", rows)
b_dolar()

@bloco("CTA (modelo de tendência)")
def b_cta():
    # posição estimada de fundos de tendência: média do sinal de 4 janelas (1, 3, 6 e 12 meses);
    # gatilho = preço de referência de cada janela (cruzar ele vira o sinal daquela janela)
    rows = []
    # validação (2016+): só no ouro o modelo acompanha o COT (corr 0,59) e tem algum acerto em 20 dias (54,5%, t 2,1);
    # em iene, franco e euro não passou → fica só o ouro
    series = {k: closes(v) for k, v in P.items() if k == "XAUUSD"}
    for a, c in series.items():
        ks = sorted(c); px = c[ks[-1]]
        if len(ks) < 260: continue
        jan = [(20, "1 mês"), (60, "3 meses"), (125, "6 meses"), (250, "12 meses")]
        sin = []; gat = []
        for n, nome in jan:
            ref = c[ks[-1 - n]]; s_ = 1 if px > ref else -1; sin.append(s_)
            gat.append({"janela": nome, "nivel": rnd(ref, ATIVOS.get(a, (None, 2))[1]), "lado": s_, "dist_pct": rnd((ref / px - 1) * 100, 2)})
        pos = sum(sin) / len(sin) * 100
        prox = min(gat, key=lambda g: abs(g["dist_pct"]))
        rows.append({"ativo": a, "preco": rnd(px, 5), "posicao": rnd(pos, 0), "gatilhos": gat, "gatilho_proximo": prox})
    if not rows: raise ValueError("sem séries")
    save("mi_cta.json", rows)
b_cta()

@bloco("Regime juros x pares")
def b_regime():
    # correlação e beta semanais (26 e 52 semanas) entre cada par e dólar/juros: mostra se a ligação está valendo agora
    def semanal(s):
        w = {}
        for d in sorted(s): w[d.isocalendar()[:2]] = (d, s[d])
        return {d: v for d, v in sorted(w.values())}
    FAT = {"DXY": (F.get("DXY"), True), "EUA 2a": (FR.get("US2Y"), False), "EUA 10a": (FR.get("US10Y"), False),
           "Juro real 10a": (FR.get("Juro real 10a"), False)}
    ESP = {"XAUUSD": -1, "USDJPY": 1, "USDCHF": 1, "EURUSD": -1}   # sinal histórico esperado (2016+)
    rows = []
    for a, esp in ESP.items():
        if a not in P: continue
        pa = semanal(closes(P[a])); ra = {}
        ks = list(pa)
        for i in range(1, len(ks)): ra[ks[i].isocalendar()[:2]] = (pa[ks[i]] / pa[ks[i - 1]] - 1) * 100
        fat = []
        for nome, (serie, pct) in FAT.items():
            if not serie: continue
            pf = semanal(serie); kf = list(pf); rf = {}
            for i in range(1, len(kf)):
                rf[kf[i].isocalendar()[:2]] = (pf[kf[i]] / pf[kf[i - 1]] - 1) * 100 if pct else (pf[kf[i]] - pf[kf[i - 1]]) * 100
            sem = sorted(set(ra) & set(rf))[:-1] if len(set(ra) & set(rf)) > 1 else []   # tira a semana em curso
            def est(n):
                ss = sem[-n:]
                if len(ss) < n * 0.8: return None, None
                x = [rf[k] for k in ss]; y = [ra[k] for k in ss]
                try: c = st.correlation(x, y); b = st.linear_regression(x, y).slope
                except Exception: return None, None
                return c, b * (1 if pct else 10)
            c26, b26 = est(26); c52, _ = est(52)
            if c26 is None: continue
            forca = "forte" if abs(c26) >= 0.4 else "média" if abs(c26) >= 0.2 else "fraca"
            fat.append({"fator": nome, "corr26": rnd(c26, 2), "corr52": rnd(c52, 2), "beta": rnd(b26, 2),
                        "unid": "% por +1% no DXY" if pct else "% por +10 bps", "forca": forca,
                        "quebrou": abs(c26) >= 0.2 and (c26 > 0) != (esp > 0)})
        if fat: rows.append({"ativo": a, "fatores": fat, "principal": max(fat, key=lambda f: abs(f["corr26"]))["fator"]})
    if not rows: raise ValueError("sem dados")
    save("mi_regime.json", rows)
b_regime()

def quantil(v, q):
    v = sorted(v); x = (len(v) - 1) * q; i = int(x); j = min(i + 1, len(v) - 1)
    return v[i] + (v[j] - v[i]) * (x - i)

FERIADOS_EUA = ("2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24")   # bolsa dos EUA fechada
K_REF = (1.00, 1.55, 2.44)   # k de 50/80/95% medido por Estratégias no XAUUSD da Vantage até 20/11/2026 (claude/quant-aprende.py)

def exc_gc(dia):
    """({sessão completa anterior a `dia`: maior distância (log) da abertura das 18h NY, GC=F 1 h}, {data: fechamento do GVZ})."""
    NY = ZoneInfo("America/New_York")
    j = json.loads(get("https://query2.finance.yahoo.com/v8/finance/chart/GC%3DF?range=730d&interval=1h", timeout=25))["chart"]["result"][0]
    q = j["indicators"]["quote"][0]; ses = {}
    for t, o, h, l in zip(j["timestamp"], q["open"], q["high"], q["low"]):
        if not (o and h and l): continue
        x = dt.datetime.fromtimestamp(t, NY); ses.setdefault((x + dt.timedelta(hours=6)).date(), []).append((x, o, h, l))
    exc = {}
    for s, b in ses.items():
        if s >= dia or s.weekday() >= 5 or len(b) < 20 or b[0][0].hour != 18: continue
        o = b[0][1]; exc[s] = max(math.log(max(y[2] for y in b) / o), math.log(o / min(y[3] for y in b)))
    return exc, closes(yahoo("^GVZ", 3))

def faixa_k(dia):
    """FAIXA DO OURO (27/11/2026 12:34): σ = fechamento anterior do GVZ / raiz(252); excursão = maior distância da abertura das 18h NY;
    k = quantis 50/80/95% de excursão/σ nas últimas 250 sessões completas ANTERIORES a `dia` (GC=F 1 h). Sessão curta ou sem a barra
    das 18h fica fora."""
    exc, g = exc_gc(dia); gd = sorted(g); z = []
    for x_ in sorted(exc):
        i = bisect.bisect_left(gd, x_) - 1
        if i < 0 or (x_ - gd[i]).days > 5: continue
        z.append((x_, exc[x_] / (g[gd[i]] / 100 / math.sqrt(252))))
    z = z[-250:]
    if len(z) < 200: raise ValueError(f"só {len(z)} sessões completas no histórico do GC")
    v = [x[1] for x in z]; i = bisect.bisect_left(gd, dia) - 1
    return {"gvz": rnd(g[gd[i]], 2), "gvz_data": gd[i].isoformat(), "k": [rnd(quantil(v, p), 3) for p in (0.5, 0.8, 0.95)], "n": len(z), "de": z[0][0].isoformat(), "ate": z[-1][0].isoformat()}

# repositório SEPARADO só de dados (pedido do dono 27/11 13h08): a chave do MT5 não alcança o código do painel
URL_REGUA_MT5 = "https://raw.githubusercontent.com/gabrid15-creator/painel-regua/main/ultimo.csv"

def mt5_linhas(txt):
    """[(epoch, abertura, máxima, mínima, fechamento)] do envio do MT5, em UTC."""
    out = []
    for l in txt.splitlines():
        c = l.split(",")
        if len(c) == 5 and c[0].isdigit(): out.append((int(c[0]),) + tuple(float(x) for x in c[1:]))
    return sorted(out)

def mt5_sessao(txt, sessao):
    """Sessão do ouro pelas barras de 1 min do MT5. Só vale com a barra da abertura (18h00 a 18h05 NY). Devolve
    (barras por hora [(início NY, abertura, máxima, mínima)], último epoch, minutos) ou None."""
    NY = ZoneInfo("America/New_York")
    b = [(dt.datetime.fromtimestamp(x[0], NY),) + x for x in mt5_linhas(txt)]
    b = [x for x in b if (x[0] + dt.timedelta(hours=6)).date() == sessao]
    if not b or b[0][0].hour != 18 or b[0][0].minute > 5: return None
    h = {}
    for x, t, o, hi, lo, c in b:
        k = (x.date(), x.hour)
        if k not in h: h[k] = [x, o, hi, lo]
        else: h[k][2] = max(h[k][2], hi); h[k][3] = min(h[k][3], lo)
    return [tuple(v) for v in h.values()], b[-1][1], len(b)

def baixa_mt5():
    try:
        t = get(URL_REGUA_MT5, timeout=8)
        return t.decode() if isinstance(t, bytes) else t
    except Exception: return None   # sem envio do MT5 (ou fora do ar): nada muda

@bloco("Faixa do ouro (k)")
def b_faixa_k():
    NY = ZoneInfo("America/New_York"); dia = (NOW.astimezone(NY) + dt.timedelta(hours=6)).date()
    while dia.weekday() >= 5: dia += dt.timedelta(days=1)
    lst = ler("mi_faixa_k.json")
    # 29/11: o k de segunda era gravado na sexta 20h com o GVZ de quarta (o de sexta ainda não tinha saído). Vale o que for calculado
    # DEPOIS da abertura da sessão (18h NY da véspera); o anterior é refeito uma vez.
    ini = dt.datetime.combine(dia - dt.timedelta(days=1), dt.time(18), NY).timestamp()
    x_ = next((x for x in lst if x.get("dia") == dia.isoformat() and x.get("gvz")), None)
    if x_ and (NOW.timestamp() < ini or x_.get("ts", 0) >= ini): return
    r = faixa_k(dia)
    aprovado = any(x.get("aprovado") for x in lst) or all(abs(a - b) <= 0.10 for a, b in zip(r["k"], K_REF))
    r.update({"dia": dia.isoformat(), "aprovado": aprovado, "ref": list(K_REF), "calculado": NOW.strftime("%d/%m %H:%M"), "ts": int(NOW.timestamp())})
    save("mi_faixa_k.json", sorted([x for x in lst if x.get("dia") != r["dia"]] + [r], key=lambda x: x["dia"])[-30:])
    if not aprovado: STATUS.append({"bloco": "Faixa do ouro (k)", "ok": False, "msg": f"k do GC {r['k']} difere mais de 0,10 da referência {list(K_REF)}: avisar Estratégias antes de publicar"})
b_faixa_k()

# ---------------------------------------------------------------- HAR + GVZ EM SOMBRA (só grava; faixa do ouro, item 4; claude/quant-aprende.py)
def _resolve(A, b):
    n = len(b); M = [A[i][:] + [b[i]] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda i: abs(M[i][c])); M[c], M[p] = M[p], M[c]
        for i in range(n):
            if i != c:
                f = M[i][c] / M[c][c]; M[i] = [u - f * v for u, v in zip(M[i], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]

def har_gvz(rv, gv):
    """rv e gv (σ diário pelo GVZ do fechamento anterior) por sessão, em ordem; gv tem um item a mais (a sessão a prever).
    Regressão do log da variância em (1, dia, média 5, média 22, log GVZ), refeita a cada dia só com o passado, do índice 23 em
    diante; devolve {índice: σ previsto} a partir do índice 150."""
    lv = [math.log(max(v, 1e-10)) for v in rv]; n = len(lv); XtX = [[0.0] * 5 for _ in range(5)]; Xty = [0.0] * 5; yty = 0.0; m = 0; out = {}
    X = lambda i: [1.0, lv[i - 1], sum(lv[i - 5:i]) / 5, sum(lv[i - 22:i]) / 22, math.log(gv[i])]
    for i in range(23, n + 1):
        if i >= 150:
            k = _resolve(XtX, Xty); var = max((yty - sum(a * b for a, b in zip(k, Xty))) / m, 0)
            out[i] = math.sqrt(math.exp(sum(a * b for a, b in zip(X(i), k)) + var / 2))
        if i < n:
            x = X(i); y = lv[i]; m += 1; yty += y * y
            for a in range(5):
                Xty[a] += x[a] * y
                for b in range(5): XtX[a][b] += x[a] * x[b]
    return out

def rv_sessoes(barras, passo):
    """{sessão: (variância realizada de 5 min, barras)} de [(epoch, fechamento)]; passo = segundos de cada barra."""
    NY = ZoneInfo("America/New_York"); s = {}
    for t, c in barras:
        d = (dt.datetime.fromtimestamp(t, NY) + dt.timedelta(hours=6)).date()
        s.setdefault(d, {})[t // 300] = c; s[d]["n"] = s[d].get("n", 0) + 1
    out = {}
    for d, v in s.items():
        n = v.pop("n"); c = [v[k] for k in sorted(v)]
        out[d] = (sum(math.log(c[i] / c[i - 1]) ** 2 for i in range(1, len(c))), n)
    return out

def pinball(e, F):
    return sum(max(q * (e - f), (q - 1) * (e - f)) for q, f in zip((0.5, 0.8, 0.95), F)) / 3

def ic_blocos(dif, base, bloco_=20, vezes=2000):
    """Intervalo de 95% (em % do erro base) da diferença média, por blocos de 20 sessões."""
    import random
    r = random.Random(1); n = len(dif); m = []
    for _ in range(vezes):
        idx = [i for s in (r.randrange(0, n - bloco_ + 1) for _ in range(n // bloco_)) for i in range(s, s + bloco_)]
        m.append(sum(dif[i] for i in idx) / len(idx) / (sum(base) / n) * 100)
    m.sort(); return [rnd(m[int(vezes * 0.025)], 1), rnd(m[int(vezes * 0.975) - 1], 1)]

@bloco("Faixa do ouro: HAR + GVZ (sombra)")
def b_har():
    NY = ZoneInfo("America/New_York"); ny = NOW.astimezone(NY); dia = (ny + dt.timedelta(hours=6)).date()
    if dia.weekday() >= 5: return
    sombra = {x["dia"]: x for x in ler("mi_har_sombra.json")}; rvs = {x["dia"]: x for x in ler("mi_har_rv.json")}
    fecha = ny.hour == 17   # sessão recém-encerrada: o envio do MT5 ainda tem o dia inteiro
    if fecha and rvs.get(dia.isoformat(), {}).get("fonte") != "MT5":
        txt = baixa_mt5()
        if txt and mt5_sessao(txt, dia):
            v = rv_sessoes([(x[0], x[4]) for x in mt5_linhas(txt)], 60).get(dia)
            if v and v[1] > 600:
                rvs[dia.isoformat()] = {"dia": dia.isoformat(), "rv": v[0], "fonte": "MT5"}
                save("mi_har_rv.json", [rvs[k] for k in sorted(rvs)])
    if dia.isoformat() in sombra:
        r_ = sombra[dia.isoformat()]; k_ = next((x for x in reversed(ler("mi_faixa_k.json")) if x["dia"] == dia.isoformat() and x.get("aprovado")), None)
        if k_ and r_.get("excursao_pct") is None:   # a comparação em sombra usa o mesmo GVZ e k da faixa publicada
            d_ = [rnd(x * k_["gvz"] / math.sqrt(252), 4) for x in k_["k"]]
            if d_ != r_["dist_gvz_pct"]: r_["dist_gvz_pct"] = d_; save("mi_har_sombra.json", [sombra[k] for k in sorted(sombra)])
        return
    if not any(x["fonte"].startswith("semente") for x in rvs.values()):
        for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados_fixos", "semente_rv.csv"), encoding="utf-8"):
            if l[:2] == "20": d_, v_ = l.strip().split(","); rvs[d_] = {"dia": d_, "rv": float(v_), "fonte": "semente (Vantage)"}
    # sessões sem MT5: futuro GC de 5 min, ajustado pela razão mediana contra a semente nos dias em comum
    j = json.loads(get("https://query2.finance.yahoo.com/v8/finance/chart/GC%3DF?range=60d&interval=5m", timeout=20))["chart"]["result"][0]
    gc = rv_sessoes([(t, c) for t, c in zip(j["timestamp"], j["indicators"]["quote"][0]["close"]) if c], 300)
    comum = [rvs[d.isoformat()]["rv"] / v for d, (v, n) in gc.items() if n > 120 and v > 0 and rvs.get(d.isoformat(), {}).get("fonte", "").startswith("semente")]
    antigo = next((x["fator_gc"] for x in rvs.values() if x.get("fator_gc")), None)
    fator = st.median(comum) if len(comum) >= 10 else antigo
    if not fator: raise ValueError("sem dias em comum entre a semente e o futuro")
    for d, (v, n) in gc.items():
        if d < dia and d.weekday() < 5 and n > 120 and d.isoformat() not in rvs:
            rvs[d.isoformat()] = {"dia": d.isoformat(), "rv": v * fator, "fonte": "GC 5 min ajustado", "fator_gc": rnd(fator, 4)}
    exc, g = exc_gc(dia); gd = sorted(g)
    def gvz(d):
        i = bisect.bisect_left(gd, d) - 1
        return g[gd[i]] if i >= 0 and (d - gd[i]).days <= 5 else None
    base = [k for k in sorted(rvs) if k < dia.isoformat() and gvz(dt.date.fromisoformat(k))]
    for k in base: rvs[k]["gvz"] = rnd(gvz(dt.date.fromisoformat(k)), 2)
    hoje_g = gvz(dia)
    if not hoje_g or len(base) < 400: raise ValueError(f"histórico curto ({len(base)} sessões) ou GVZ ausente")
    save("mi_har_rv.json", [rvs[k] for k in sorted(rvs)])
    sig = har_gvz([rvs[k]["rv"] for k in base], [rvs[k]["gvz"] / 100 / math.sqrt(252) for k in base] + [hoje_g / 100 / math.sqrt(252)])
    z = [exc[d] / sig[i] for i, d in ((i, dt.date.fromisoformat(k)) for i, k in enumerate(base)) if i in sig and d in exc][-250:]
    if len(z) < 100: raise ValueError(f"só {len(z)} sessões para o k do HAR")
    k_h = [quantil(z, q) for q in (0.5, 0.8, 0.95)]; sh = sig[len(base)]
    k_atual = next((x for x in reversed(ler("mi_faixa_k.json")) if x["dia"] == dia.isoformat() and x.get("aprovado")), None)
    if not k_atual: raise ValueError("sem o k da faixa publicada para comparar")
    sombra[dia.isoformat()] = {"dia": dia.isoformat(), "calculado": NOW.strftime("%d/%m %H:%M"), "ts": int(NOW.timestamp()), "sessoes_base": len(base), "ultima_base": base[-1], "gvz": rnd(hoje_g, 2),
                               "sigma_har_pct": rnd(sh * 100, 4), "k_har": [rnd(x, 3) for x in k_h], "n_k": len(z), "fator_gc": rnd(fator, 4),
                               "dist_har_pct": [rnd(x * sh * 100, 4) for x in k_h],
                               "dist_gvz_pct": [rnd(x * k_atual["gvz"] / math.sqrt(252), 4) for x in k_atual["k"]]}
    # placar: só previsões gravadas antes de a sessão acabar, com a sessão completa no futuro
    for k, r in sombra.items():
        d = dt.date.fromisoformat(k)
        if d in exc and r.get("excursao_pct") is None:
            r["excursao_pct"] = rnd(exc[d] * 100, 4); r["conta"] = r["ts"] < dt.datetime.combine(d, dt.time(17), NY).timestamp() and k not in FERIADOS_EUA
            r["erro_har"] = rnd(pinball(r["excursao_pct"], r["dist_har_pct"]), 5); r["erro_gvz"] = rnd(pinball(r["excursao_pct"], r["dist_gvz_pct"]), 5)
    saida = [sombra[k] for k in sorted(sombra)][-800:]
    save("mi_har_sombra.json", saida)
    v = [x for x in saida if x.get("conta")]; msg = f"{len(v)} sessões no placar (troca exige 60)"
    if v: msg += f"; erro HAR contra GVZ {(sum(x['erro_har'] for x in v) / sum(x['erro_gvz'] for x in v) - 1) * 100:+.1f}%"
    if len(v) >= 60: msg += f", intervalo 95% {ic_blocos([x['erro_har'] - x['erro_gvz'] for x in v], [x['erro_gvz'] for x in v])}"
    STATUS.append({"bloco": "Faixa do ouro: HAR + GVZ (sombra)", "ok": True, "msg": msg})
b_har()

@bloco("Faixa esperada (opções)")
def b_faixa():
    # volatilidade implícita de 30 dias → faixa de ±1σ e ±2σ para dia, semana e mês
    # validação ouro (GVZ, 2016+): semana ±1σ conteve 74% dos fechamentos (teórico 68%), ±2σ 96%
    FONTE = {"XAUUSD": ("GLD", "^GVZ"), "USDJPY": ("FXY", None), "USDCHF": ("FXF", None), "EURUSD": ("FXE", None), "GBPUSD": (None, None),
             "NAS100": (None, "^VXN")}   # P11 (26/11/2026): VXN testado (testes/faixa_vxn.py, 2001+: dia ±1σ 77–78%, ±2σ 97,5%, metades estáveis)
    rows = []; hist = {(h["ativo"], h["data"]): h for h in ler("mi_faixa_hist.json")}
    fx0 = ler("mapa_fixo.json"); FIXO = fx0[0] if fx0 else {}
    MH = {f"{h['ativo']}|{h['tipo']}|{h['ini']}": h for h in ler("mi_mapa_hist.json")}   # histórico do mapa (backtest diário)
    for a, (etf, idx) in FONTE.items():
        if a not in P: continue
        iv = None; fonte = ""
        if idx:
            try: iv = last(closes(yahoo(idx, 0.1))); fonte = "índice " + idx.strip("^") + " (Cboe)"
            except Exception: pass
        c = closes(P[a]); px = c[max(c)]; casas = ATIVOS[a][1]
        if iv is None and a != "XAUUSD":   # moedas: vol. implícita dos prêmios do balcão (DTCC, dtcc.py; testes/vol_dtcc.py: melhor que a realizada nos 4 pares)
            try:
                ot = ler("mi_otc.json")[0]; vi = next((x.get("vol_impl") for x in ot["pares"] if x["ativo"] == a), None)
                idade = (NOW - dt.datetime.strptime(ot["meta"]["atualizado"], "%Y-%m-%d %H:%M UTC").replace(tzinfo=dt.timezone.utc)).total_seconds()
                if vi and vi.get("iv") and idade < 3 * 3600: iv = vi["iv"]; fonte = f"opções de balcão (DTCC, {vi['negocios']} negócios nas últimas 24 h)"
            except Exception: pass
        if iv is None:   # moedas: opções dos ETFs são pouco negociadas → vol. realizada de 21 dias × 1,09 (testado 2016+: ±1σ 72–73%, ±2σ 93–95%)
            ks_ = sorted(c)[-22:]; r_ = [math.log(c[ks_[i]] / c[ks_[i - 1]]) for i in range(1, len(ks_))]
            iv = st.stdev(r_) * math.sqrt(252) * 100 * 1.09; fonte = "vol. realizada de 21 dias + prêmio típico (testada)"
        fx = []
        for n, nome in ((1, "dia"), (5, "semana"), (21, "mês")):
            sd = iv / 100 * math.sqrt(n / 252)
            fx.append({"prazo": nome, "pct": rnd(sd * 100, 2),
                       "s1": [rnd(px * math.exp(-sd), casas), rnd(px * math.exp(sd), casas)],
                       "s2": [rnd(px * math.exp(-2 * sd), casas), rnd(px * math.exp(2 * sd), casas)]})
        row = {"ativo": a, "preco": rnd(px, casas), "iv": rnd(iv, 2), "fonte": fonte, "faixas": fx, "validado": True}
        # nível da vol.: compara com a média de 1, 3 e 5 anos (peso 50/30/20). Ouro: do próprio GVZ; moedas: vol. realizada × 1,1 (prêmio típico)
        try:
            if idx: g = closes(yahoo(idx, 5)); ref = idx.strip("^")
            else:
                ks_ = sorted(c); g = {}
                for i_ in range(22, len(ks_)):
                    if i_ % 5: continue
                    r_ = [math.log(c[ks_[k]] / c[ks_[k - 1]]) for k in range(i_ - 20, i_ + 1)]
                    g[ks_[i_]] = st.stdev(r_) * math.sqrt(252) * 100 * 1.1
                ref = "vol. realizada + prêmio típico"
            fim_ = max(g); med = {}
            for n_ in (1, 3, 5):
                v_ = [v for d, v in g.items() if d >= fim_ - dt.timedelta(days=365 * n_)]
                if v_: med[n_] = st.mean(v_)
            media = sum(med[n_] * w for n_, w in ((1, .5), (3, .3), (5, .2)) if n_ in med) / sum(w for n_, w in ((1, .5), (3, .3), (5, .2)) if n_ in med)
            q = iv / media
            row["nivel"] = {"media": rnd(media, 1), "m1": rnd(med.get(1), 1), "m3": rnd(med.get(3), 1), "m5": rnd(med.get(5), 1), "ref": ref, "razao": rnd(q, 2),
                            "txt": "bem acima do normal" if q >= 1.25 else "acima do normal" if q >= 1.1 else "bem abaixo do normal" if q <= 0.8 else "abaixo do normal" if q <= 0.9 else "normal"}
        except Exception: pass
        if a in ("XAUUSD", "USDJPY"):   # vol. implícita da CME: straddle no dinheiro (ajuste do pregão anterior) → σ ≈ straddle ÷ (0,8 × F × √T); iene: F e strikes em JPY/USD, a % vale igual
            try:
                cad = [o for o in ler("ouro_cadeia.json" if a == "XAUUSD" else "iene_cadeia.json") if o.get("settle") not in (None, "") and len(str(o.get("venc"))) == 10]
                melhor = None
                for v in sorted({o["venc"] for o in cad}):
                    ln = [o for o in cad if o["venc"] == v]; pg = dt.date.fromisoformat(ln[0]["data_pregao"]); d = (dt.date.fromisoformat(v) - pg).days
                    if sum(1 for i in range(1, d + 1) if (pg + dt.timedelta(i)).weekday() < 5) < 3: continue   # ≥ 3 dias ÚTEIS (a série de seg/ter, com fim de semana no meio, dava vol. baixa demais)
                    F = float(ln[0]["futuro"]); ks = {}
                    for o in ln: ks.setdefault(float(o["strike"]), {})[str(o["tipo"])[0]] = float(o["settle"])
                    k = min((k for k in ks if "C" in ks[k] and "P" in ks[k]), key=lambda k: abs(k - F), default=None)
                    if k is not None: melhor = (v, pg, d, F, ks[k]["C"] + ks[k]["P"]); break
                if melhor:
                    v, pg, d, F, st_ = melhor; ivc = st_ / (0.798 * F * math.sqrt(d / 365)) * 100
                    row["cme"] = {"iv": rnd(ivc, 2), "pregao": pg.isoformat(), "venc": v, "faixas": [
                        {"prazo": f["prazo"], "pct": rnd(ivc / 100 * math.sqrt(n / 252) * 100, 2),
                         "s1": [rnd(px * math.exp(-ivc / 100 * math.sqrt(n / 252)), casas), rnd(px * math.exp(ivc / 100 * math.sqrt(n / 252)), casas)],
                         "s2": [rnd(px * math.exp(-2 * ivc / 100 * math.sqrt(n / 252)), casas), rnd(px * math.exp(2 * ivc / 100 * math.sqrt(n / 252)), casas)]}
                        for f, n in zip(fx, (1, 5, 21))]}
            except Exception as e: STATUS.append({"bloco": "Faixa CME " + a, "ok": False, "msg": str(e)[:120]})
        # aberturas do dia (18h NY, todos os ativos: reabertura da CME; pedido do dono 18/11, bate com o candle da corretora) e da semana, e máxima/mínima desde então, para o mapa de probabilidades
        # NAS100: só a faixa do VXN a partir do preço de agora; o mapa (sessão 18h NY, toque, rompimento, dia normal) não foi feito nem testado
        # para o índice à vista (abre 9h30 NY) → fica de fora
        if a != "NAS100":
          try:
            j = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ATIVOS[a][0])}?range=10d&interval=1h"))["chart"]["result"][0]
            q = j["indicators"]["quote"][0]; NYz = ZoneInfo("America/New_York")
            fz = SPOT.get("fator_intra", SPOT["fator"]) if a == "XAUUSD" else 1   # ouro no à vista
            bars = [(dt.datetime.fromtimestamp(t, NYz), o * fz, h * fz, l * fz) for t, o, h, l in zip(j["timestamp"], q["open"], q["high"], q["low"]) if o and h and l]
            sess = lambda d: (d + dt.timedelta(hours=6)).date()   # dia de negociação começa 18h NY (20h BRT; 19h no horário de verão americano)
            hoje_s = sess(bars[-1][0])
            # 27/11/2026: no feriado de 26/11 o Yahoo parou as barras de 1 h de TODOS os futuros da CME em 25/11 23h NY e o mapa do ouro não virou
            # a sessão (seguia "qua 20h → qui 20h"). Agora a sessão segue o RELÓGIO (18h NY) em dia útil; sem barra da sessão nova,
            # a abertura é o preço da 1ª coleta, congelado (ab_est) e marcado como estimado.
            s_rel = sess(NOW.astimezone(NYz))
            if s_rel > hoje_s and s_rel.weekday() < 5: hoje_s = s_rel
            dia = [b for b in bars if sess(b[0]) == hoje_s]; ab_est = False
            seg = hoje_s - dt.timedelta(days=hoje_s.weekday()); sem = [b for b in bars if sess(b[0]) >= seg]
            # σ congelado na 1ª coleta da sessão (dia) e da semana: os níveis são projetados na abertura e não mudam até a próxima
            kd, kw = f"{a}|{hoje_s}", f"{a}|sem|{seg}"   # chave da semana separada: na segunda hoje_s == seg e o σ da semana saía igual ao do dia
            if kd not in FIXO:
                iv_d = iv
                if a == "XAUUSD":   # ouro: σ do dia = fechamento ANTERIOR do GVZ (o mesmo do cálculo do k)
                    try:
                        gz = closes(yahoo("^GVZ", 0.1)); iv_d = [gz[d_] for d_ in sorted(gz) if d_ < hoje_s][-1]
                    except Exception: pass
                FIXO[kd] = {"sd": iv_d / 100 / math.sqrt(252), "em": NOW.strftime("%d/%m %H:%M"), "gvz": rnd(iv_d, 2)}
            if kw not in FIXO: FIXO[kw] = {"sd": iv / 100 / math.sqrt(252) * math.sqrt(5), "em": NOW.strftime("%d/%m %H:%M")}
            sd = FIXO[kd]["sd"]
            # ouro: a abertura só é real se a 1ª barra é a das 18h NY. Sem o usuário, busca em 5 min e no próprio contrato, em toda coleta,
            # até a fonte entregar (27/11/2026). Moedas: o Yahoo FX não tem o domingo 18h (tratado abaixo, na semana).
            if not dia or (a == "XAUUSD" and dia[0][0].hour != 18):
                for sym_, iv_ in ((ATIVOS[a][0], "5m"),) + (((REGUA["contrato"] + ".CMX", "1h"), (REGUA["contrato"] + ".CMX", "5m")) if a == "XAUUSD" else ()):
                    try:
                        j5 = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym_)}?range=5d&interval={iv_}"))["chart"]["result"][0]; q5_ = j5["indicators"]["quote"][0]
                        b5 = [(dt.datetime.fromtimestamp(t, NYz), o * fz, h * fz, l * fz) for t, o, h, l in zip(j5["timestamp"], q5_["open"], q5_["high"], q5_["low"]) if o and h and l]
                        b5 = [b for b in b5 if sess(b[0]) == hoje_s]
                        if b5 and b5[0][0].hour == 18:
                            dia = b5; sem = [b for b in sem if sess(b[0]) < hoje_s] + b5; break
                    except Exception: pass
            if not dia or (a == "XAUUSD" and dia[0][0].hour != 18):
                ab0 = FIXO[kd].setdefault("ab_est", dia[0][1] if dia else px); ab_est = True
                dia = [(NOW.astimezone(NYz), ab0, max(ab0, px), min(ab0, px))]
                if not sem or sess(sem[-1][0]) < hoje_s: sem = sem + dia
            # ouro: abertura pelas barras do MT5 da Vantage (pedido do dono 27/11 13h08). Só com o alinhamento já conferido
            # (último pregão da régua MT5 com 60+ minutos e dispersão até US$ 1: horário e contrato batem).
            ab_fonte = None
            if a == "XAUUSD":
                try:
                    rg = ler("mi_regua_mt5.json")
                    if rg and rg[-1]["n"] >= 60 and rg[-1]["desvio"] <= 1.0:
                        txt_ = baixa_mt5(); m5 = mt5_sessao(txt_, hoje_s) if txt_ else None
                        if m5 and abs(m5[0][0][1] / px - 1) < 0.06:
                            o5 = FIXO[kd].setdefault("ab_mt5", m5[0][0][1])
                            # aberta: o envio precisa ter menos de 40 min para valer a máxima e a mínima; encerrada: vale como está
                            if NOW.timestamp() - m5[1] < 40 * 60 or sess(NOW.astimezone(NYz)) > hoje_s:
                                sem = [b for b in sem if sess(b[0]) < hoje_s] + m5[0]; dia = m5[0]; ab_est = False; ab_fonte = "MT5 da Vantage"
                        o5 = FIXO[kd].get("ab_mt5")
                        if o5 and not ab_fonte:   # envio parado: a abertura fica a do MT5; máxima e mínima só com as barras do futuro completas
                            n_ = len(dia); primeiro = (dia[0][0], o5, max(dia[0][2], o5), min(dia[0][3], o5))
                            sem = [b for b in sem if sess(b[0]) < hoje_s] + [primeiro] + dia[1:]; dia = [primeiro] + dia[1:]; ab_fonte = "MT5 da Vantage"
                except Exception as e: STATUS.append({"bloco": "Abertura pelo MT5", "ok": False, "msg": str(e)[:120]})
            # abertura conferida no gráfico da Vantage quando a fonte não trouxe a barra das 18h00 (30/11: o Yahoo só tinha a das 18h10)
            conf_ = ABERTURA_CONFERIDA.get((a, hoje_s))
            if conf_ and not ab_fonte and dia:
                dia = [(dia[0][0], conf_, max(dia[0][2], conf_), min(dia[0][3], conf_))] + dia[1:]; ab_est = False; ab_fonte = "conferida no gráfico da Vantage"
            if sem:
                cs_ = ABERTURA_CONFERIDA.get((a, sess(sem[0][0])))
                if cs_: sem = [(sem[0][0], cs_, max(sem[0][2], cs_), min(sem[0][3], cs_))] + sem[1:]
            if a == "XAUUSD" and not ab_fonte and not ab_est and dia and dia[0][0].minute:
                STATUS.append({"bloco": "Ouro: abertura", "ok": False, "msg": f"a fonte não trouxe a barra das 18h00: abertura pela das 18h{dia[0][0].minute:02d} (NY), pode diferir da corretora"})
            ab_sem = sem[0][1] if sem else None
            if a != "XAUUSD" and sem and sem[0][0].hour != 18:   # Yahoo FX sem o domingo 18h–19h NY: abertura pelo futuro × razão à vista/futuro na 1ª hora comum
                try:
                    fsym = {"EURUSD": ("6E=F", 1), "GBPUSD": ("6B=F", 1), "USDJPY": ("6J=F", -1), "USDCHF": ("6S=F", -1)}[a]
                    jw = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(fsym[0])}?range=10d&interval=1h"))["chart"]["result"][0]
                    fo = {dt.datetime.fromtimestamp(t, NYz).replace(minute=0): o for t, o in zip(jw["timestamp"], jw["indicators"]["quote"][0]["open"]) if o}
                    abre = dt.datetime.combine(seg - dt.timedelta(days=1), dt.time(18), NYz); f18 = fo.get(abre); fc = fo.get(sem[0][0].replace(minute=0))
                    if f18 and fc: ab_sem = sem[0][1] * (f18 / fc) ** fsym[1]
                except Exception: pass
            hab = 18   # todos abrem às 18h de NY (CME reabre; mesmo horário dos testes)
            hb = lambda d: dt.datetime.combine(d, dt.time(hab), NYz).astimezone(BRT).strftime("%a %d/%m %Hh").replace("Mon", "seg").replace("Tue", "ter").replace("Wed", "qua").replace("Thu", "qui").replace("Fri", "sex").replace("Sat", "sáb").replace("Sun", "dom")
            # amplitude da Ásia + Londres (18h → 9h NY) em σ do dia, só depois das 9h NY (testes/range_cedo.py: prevê o tamanho do resto do dia)
            # medida no FUTURO da CME (máx./mín. do Yahoo FX têm picos falsos); amplitude em log não depende da cotação (6J = 1/USDJPY)
            amp_cedo = None
            try:
                if 9 <= NOW.astimezone(NYz).hour < 17:
                    fs = {"EURUSD": "6E=F", "GBPUSD": "6B=F", "USDJPY": "6J=F", "USDCHF": "6S=F", "XAUUSD": "GC=F"}.get(a)
                    jf = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(fs)}?range=5d&interval=1h"))["chart"]["result"][0] if fs else None
                    if jf:
                        qf = jf["indicators"]["quote"][0]
                        ce = [(h, l) for t, h, l in zip(jf["timestamp"], qf["high"], qf["low"]) if h and l and sess(dt.datetime.fromtimestamp(t, NYz)) == hoje_s
                              and (dt.datetime.fromtimestamp(t, NYz).hour >= 18 or dt.datetime.fromtimestamp(t, NYz).hour < 9)]
                        if len(ce) >= 12: amp_cedo = math.log(max(h for h, l in ce) / min(l for h, l in ce)) / sd
            except Exception: pass
            row["mapa"] = {"sd_dia": rnd(sd, 6), "sd_sem": rnd(FIXO[kw]["sd"], 6), "proj_dia": FIXO[kd]["em"], "proj_sem": FIXO[kw]["em"], "amp_cedo": rnd(amp_cedo, 2) if amp_cedo else None,
                           "dia_ini": hb(hoje_s - dt.timedelta(days=1)), "dia_fim": hb(hoje_s),
                           "sem_ini": hb(seg - dt.timedelta(days=1)),
                           "sem_fim": dt.datetime.combine(seg + dt.timedelta(days=4), dt.time(17), NYz).astimezone(BRT).strftime("sex %d/%m %Hh"),   # fechamento de sexta (17h NY) para todos
                           "ab_dia": rnd(dia[0][1], casas), "max_dia": None if ab_est else rnd(max(b[2] for b in dia), casas), "min_dia": None if ab_est else rnd(min(b[3] for b in dia), casas),
                           "ab_sem": rnd(ab_sem, casas), "max_sem": rnd(max(b[2] for b in sem), casas), "min_sem": rnd(min(b[3] for b in sem), casas),
                           # horários (ms) de início e fim, para a chance "agora" (preço atual e tempo que falta)
                           "ts_dia_ini": int(dt.datetime.combine(hoje_s - dt.timedelta(days=1), dt.time(hab), NYz).timestamp() * 1000),
                           "ts_dia_fim": int(dt.datetime.combine(hoje_s, dt.time(hab), NYz).timestamp() * 1000),
                           "ts_sem_ini": int(dt.datetime.combine(seg - dt.timedelta(days=1), dt.time(hab), NYz).timestamp() * 1000),
                           "ts_sem_fim": int(dt.datetime.combine(seg + dt.timedelta(days=4), dt.time(17), NYz).timestamp() * 1000),
                           "preco": rnd(px, casas), "ab_estimada": ab_est, "ab_fonte": ab_fonte}
            mp = row["mapa"]
            if a == "XAUUSD":   # FAIXA DO OURO (27/11 12:34): teto e piso de 50/80/95% da maior distância da abertura; registro diário
                try:
                    ks_k = [x for x in ler("mi_faixa_k.json") if x.get("aprovado") and x["dia"] <= hoje_s.isoformat()]
                    if ks_k:
                        e_ = ks_k[-1]; s_ = FIXO[kd]["sd"]; o_ = mp["ab_dia"]
                        fxs = [{"p": p_, "k": k_, "baixo": rnd(o_ * math.exp(-k_ * s_), casas), "cima": rnd(o_ * math.exp(k_ * s_), casas)} for p_, k_ in zip((50, 80, 95), e_["k"])]
                        reg = {x["dia"]: x for x in ler("mi_faixa_ouro.json")}; ds = hoje_s.isoformat(); d_ = reg.get(ds) or {"dia": ds}
                        horas = len({(b[0].date(), b[0].hour) for b in dia})
                        if ab_est or horas >= d_.get("barras", 0):
                            d_.update({"gvz": FIXO[kd].get("gvz") or e_.get("gvz"), "sigma_pct": rnd(s_ * 100, 4), "k": e_["k"], "k_dia": e_["dia"], "abertura": mp["ab_dia"], "ab_estimada": ab_est,
                                       "maxima": mp["max_dia"], "minima": mp["min_dia"], "barras": 0 if ab_est else horas, "feriado": ds in FERIADOS_EUA, "faixas": fxs,
                                       "saiu": None if ab_est else {str(f_["p"]): bool(mp["max_dia"] > f_["cima"] or mp["min_dia"] < f_["baixo"]) for f_ in fxs}})
                            reg[ds] = d_
                        s_rel_ = sess(NOW.astimezone(NYz)).isoformat()   # sessão encerrada = anterior à do relógio
                        for x in reg.values():
                            x["encerrada"] = x["dia"] < s_rel_
                            x["conta"] = bool(x["encerrada"] and not x.get("ab_estimada") and not x.get("feriado") and x.get("barras", 0) >= 20 and x.get("saiu"))
                        val = [x for x in reg.values() if x["conta"]]
                        mp["teto"] = {"faixas": fxs, "k_dia": e_["dia"], "n": e_["n"],
                                      "acerto": {"sessoes": len(val), "desde": min((x["dia"] for x in val), default=None),
                                                 **{p_: rnd(100 * sum(not x["saiu"][p_] for x in val) / len(val), 0) if val else None for p_ in ("50", "80", "95")}}}
                        save("mi_faixa_ouro.json", [reg[k_] for k_ in sorted(reg)][-1500:])
                    else: STATUS.append({"bloco": "Faixa do ouro", "ok": False, "msg": "sem k aprovado: faixa nova não publicada"})
                except Exception as e: STATUS.append({"bloco": "Faixa do ouro", "ok": False, "msg": str(e)[:150]})
            # faixa do DIA e da SEMANA: a partir do preço de ABERTURA e com o σ congelado, a mesma conta do mapa (24/11/2026: a faixa saía centrada no
            # preço de agora e mudava a cada coleta, e a leitura da IA, o mapa e o 0DTE mostravam números diferentes). Mês continua no preço de agora.
            def _recentra(fxl, base, sdv, ivc=None):
                s_ = sdv if ivc is None else ivc / 100 * math.sqrt({"dia": 1, "semana": 5}[fxl["prazo"]] / 252)
                fxl.update({"pct": rnd(s_ * 100, 2), "s1": [rnd(base * math.exp(-s_), casas), rnd(base * math.exp(s_), casas)],
                            "s2": [rnd(base * math.exp(-2 * s_), casas), rnd(base * math.exp(2 * s_), casas)], "fixo": True})
            _recentra(row["faixas"][0], mp["ab_dia"], mp["sd_dia"]); _recentra(row["faixas"][1], mp["ab_sem"], mp["sd_sem"])
            if row.get("cme"):
                for fxl, base in ((row["cme"]["faixas"][0], mp["ab_dia"]), (row["cme"]["faixas"][1], mp["ab_sem"])): _recentra(fxl, base, None, row["cme"]["iv"])
            # lateralidade: o dia de ONTEM foi estreito, normal ou largo? (testes/lateralidade.py: ontem estreito → hoje estreito 28–41%; ontem largo → 16–22%).
            # Barras diárias dos futuros (as mesmas do teste); só dias completos; 1 vez por sessão.
            try:
                kl = f"lat|{a}|{hoje_s}"
                if kl not in FIXO:
                    fs_ = {"EURUSD": "6E=F", "GBPUSD": "6B=F", "USDJPY": "6J=F", "USDCHF": "6S=F", "XAUUSD": "GC=F"}[a]
                    jd = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(fs_)}?range=60d&interval=1d"))["chart"]["result"][0]; qd = jd["indicators"]["quote"][0]
                    bs = [(dt.datetime.fromtimestamp(t, NYz).date(), h_, l_) for t, h_, l_ in zip(jd["timestamp"], qd["high"], qd["low"]) if h_ and l_ and h_ > l_]
                    bs = [x for x in bs if x[0] < NOW.astimezone(NYz).date()]
                    if len(bs) >= 22:
                        am_ = [math.log(h_ / l_) for _, h_, l_ in bs]; rel_ = am_[-1] / st.mean(am_[-21:-1])
                        FIXO[kl] = {"ontem": bs[-1][0].isoformat(), "rel": rnd(rel_, 2), "estado": "estreito" if rel_ <= 0.70 else "largo" if rel_ >= 1.40 else "normal"}
                if kl in FIXO: row["lateral"] = FIXO[kl]
            except Exception: pass
            if ab_est: MH.pop(f"{a}|dia|{hoje_s}", None)   # abertura estimada não entra na conferência
            else: MH[f"{a}|dia|{hoje_s}"] = {"ativo": a, "tipo": "dia", "ini": str(hoje_s), "ab": mp["ab_dia"], "sd": mp["sd_dia"], "max": mp["max_dia"], "min": mp["min_dia"]}
            MH[f"{a}|sem|{seg}"] = {"ativo": a, "tipo": "sem", "ini": str(seg), "ab": mp["ab_sem"], "sd": mp["sd_sem"], "max": mp["max_sem"], "min": mp["min_sem"]}
          except Exception as e: STATUS.append({"bloco": "Mapa " + a, "ok": False, "msg": str(e)[:120]})
        rows.append(row)
        hist[(a, NOW.date().isoformat())] = {"ativo": a, "data": NOW.date().isoformat(), "iv": rnd(iv, 2), "preco": rnd(px, casas)}
    # DIÁRIO DE LATERALIDADE (24/11/2026, pedido do dono: acompanhar quando o mercado fica lateral, inclusive em dia de notícia): 1 registro por sessão
    # (atualizado a cada coleta entre 16h e 18h NY; o último fica com a sessão completa). Amplitude do dia em σ, corpo e os red folders do dia.
    try:
        nyN = NOW.astimezone(ZoneInfo("America/New_York")); mn = nyN.hour * 60 + nyN.minute
        if nyN.weekday() < 5 and 16 * 60 <= mn < 18 * 60:
            ld = {x["dia"]: x for x in ler("mi_lateral_diario.json")}
            sessN = (nyN + dt.timedelta(hours=6)).date().isoformat()
            red = [f"{x['hora']} {x['moeda']} {x['evento']}" for x in ler("mi_agenda.json") if x.get("data") == NOW.date().isoformat() and x.get("impacto") == "Alto"]
            at_ = {}
            for r_ in rows:
                m_ = r_.get("mapa") or {}
                if m_.get("ab_dia") and m_.get("sd_dia") and m_.get("max_dia") is not None:
                    am = math.log(m_["max_dia"] / m_["min_dia"]); at_[r_["ativo"]] = {"abertura": m_["ab_dia"], "max": m_["max_dia"], "min": m_["min_dia"], "fechamento": m_["preco"],
                        "sigma_pct": rnd(m_["sd_dia"] * 100, 3), "amplitude_sigma": rnd(am / m_["sd_dia"], 2), "corpo_pct_amplitude": rnd(abs(math.log(m_["preco"] / m_["ab_dia"])) / am * 100, 0) if am else None}
            ld[sessN] = {"dia": sessN, "semana_dia": nyN.strftime("%a"), "red_folder": red, "ativos": at_, "atualizado": nyN.strftime("%H:%M") + " NY"}
            save("mi_lateral_diario.json", sorted(ld.values(), key=lambda x: x["dia"])[-800:])
    except Exception as e: STATUS.append({"bloco": "Diário de lateralidade", "ok": False, "msg": str(e)[:120]})
    if not rows: raise ValueError("sem volatilidade")
    corte_ = str(NOW.date() - dt.timedelta(days=21))   # guarda 3 semanas por data (o corte antigo por ordem alfabética podia apagar o EURUSD do dia)
    save("mapa_fixo.json", [{k: v for k, v in sorted(FIXO.items()) if k.rsplit("|", 1)[1] >= corte_}])
    save("mi_mapa_hist.json", sorted(MH.values(), key=lambda h: (h["ini"], h["ativo"], h["tipo"]))[-6000:])
    save("mi_faixa.json", rows)
    # var. do dia do ouro desde a ABERTURA da sessão (o candle da corretora). A barra diária do GC=F fecha no ajuste (13h30 NY):
    # em 26/11/2026 o painel dava +0,8% num dia de -0,7% contra a abertura. Sem o mapa, fica a conta antiga.
    m_ = next((r.get("mapa") for r in rows if r["ativo"] == "XAUUSD"), None)
    if m_ and m_.get("ab_dia") and m_.get("preco") and not m_.get("ab_estimada"):   # abertura estimada: fica a var. contra o fechamento anterior
        at_ = ler("mi_ativos.json")
        for x in at_:
            if x["ativo"] == "XAUUSD": x["var_1d"] = rnd((m_["preco"] / m_["ab_dia"] - 1) * 100, 2)
        save("mi_ativos.json", at_)
    save("mi_faixa_hist.json", sorted(hist.values(), key=lambda h: (h["ativo"], h["data"]))[-4000:])
b_faixa()


def gregas(lst, S, T):
    """Exposição agregada dos bancos às opções que vencem HOJE (D+0), convenção de mercado: calls +, puts −.
    lst = [(strike, 'C'/'P', contratos, vol_impl_decimal, multiplicador)]. Devolve, em US$ de ouro:
    gex = compra(+)/venda(−) de hedge para cada +1% no preço (gamma); charm = fluxo de hedge até o vencimento só pela passagem do
    tempo (+ = bancos compram, empurra para cima); vanna = fluxo se a vol. implícita cair 1 ponto (+ = compram)."""
    gx = ch_ = va = 0
    for k, cp, n, iv, m in lst:
        if iv <= 0 or n <= 0 or k <= 0: continue
        sq = iv * math.sqrt(T); d1 = (math.log(S / k) + iv * iv * T / 2) / sq; d2 = d1 - sq; ph = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi)
        sg = 1 if cp == "C" else -1; q = sg * n * m
        gx += q * ph / (S * sq) * S * S * 0.01                  # Δ dos bancos ganha isto por +1% → hedge vende isto (gamma +: vende na alta)
        no_venc = 1 if S > k else 0 if S < k else 0.5           # delta da call no vencimento, com o preço parado
        nd1 = (1 + math.erf(d1 / math.sqrt(2))) / 2
        ch_ += -q * (no_venc - nd1) * S                          # variação REAL do delta até o vencimento (put e call mudam igual); hedge = −Δ
        va += -q * (-ph * d2 / iv) * (-0.01) * S                 # dΔ/dσ = −φ·d2/σ; vol. −1 ponto; hedge = −Δ
    return {"gex_usd_1pct": rnd(gx / 1e6, 2), "charm_usd_ate_venc": rnd(ch_ / 1e6, 2), "vanna_usd_vol_menos1": rnd(va / 1e6, 2), "unid": "US$ milhões"}


def gld_yahoo():
    """Cadeia de opções do GLD pelo Yahoo (API pública, com o 'crumb' que o próprio site do Yahoo usa), no mesmo formato da Cboe.
    Reserva para quando a Cboe recusa o acesso (23/11/2026: a Cboe passou a devolver 403 para o servidor da coleta)."""
    import http.cookiejar
    NYz = ZoneInfo("America/New_York"); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def rq(u):
        if restante() <= 5: raise Estourou("limite total de 4 min atingido")
        return op.open(urllib.request.Request(u, headers=UA), timeout=min(15, max(2, restante() - 2))).read()
    try: rq("https://fc.yahoo.com")
    except Exception: pass   # responde 404 mas grava o cookie
    crumb = rq("https://query1.finance.yahoo.com/v1/test/getcrumb").decode().strip()
    base = f"https://query2.finance.yahoo.com/v7/finance/options/GLD?crumb={urllib.parse.quote(crumb)}"
    r0 = json.loads(rq(base))["optionChain"]["result"][0]; q = r0["quote"]
    # P6 (26/11/2026): todos os vencimentos, como a Cboe (antes só ≤ 40 dias: o put/call total saía 0,44 × 0,29); para se o tempo apertar
    datas = sorted(r0["expirationDates"])
    cad = {r0["options"][0]["expirationDate"]: r0["options"][0]}
    for d in datas:
        if d in cad: continue
        if d > time.time() + 40 * 86400 and restante() < 90: break
        try: cad[d] = json.loads(rq(base + f"&date={d}"))["optionChain"]["result"][0]["options"][0]
        except Exception: continue
    ops = []; S0 = q["regularMarketPrice"]; N = st.NormalDist().cdf
    def delta(k, iv, T, cp):   # P6: o Yahoo não manda delta → Black-Scholes pela vol. implícita do próprio Yahoo (juro e dividendo 0)
        if not (iv and 0.02 < iv < 3 and T > 0 and k > 0): return 0
        d1 = (math.log(S0 / k) + iv * iv * T / 2) / (iv * math.sqrt(T)); return N(d1) if cp == "C" else N(d1) - 1
    for ex in cad.values():
        T = max(ex["expirationDate"] + 21 * 3600 - time.time(), 3600) / (365 * 86400)   # vence 16h NY ≈ 21h UTC
        for lado in ("calls", "puts"):
            for o in ex.get(lado, []):
                iv = o.get("impliedVolatility") or 0
                ops.append({"option": o["contractSymbol"], "open_interest": o.get("openInterest") or 0, "volume": o.get("volume") or 0, "iv": iv,
                            "bid": o.get("bid") or 0, "ask": o.get("ask") or 0, "last_trade_price": o.get("lastPrice") or 0,
                            "delta": delta(o.get("strike") or 0, iv, T, "C" if lado == "calls" else "P")})
    if len(ops) < 50: raise ValueError(f"cadeia do Yahoo incompleta ({len(ops)} opções)")
    lt = dt.datetime.fromtimestamp(q["regularMarketTime"], NYz).replace(tzinfo=None).isoformat()
    return {"current_price": q["regularMarketPrice"], "close": q["regularMarketPrice"], "last_trade_time": lt, "options": ops, "_fonte": "Yahoo"}

GLD_CAMPOS = ("faixa_pct", "faixa", "s1", "call_wall", "put_wall", "gamma_flip", "max_pain", "regime", "greg_gld", "pin_gld")
CME_CAMPOS = ("call_wall", "put_wall", "max_pain", "gamma_flip", "gamma_flip_f", "faixa", "faixa_pct", "s1", "regime", "greg", "pin", "pcr_oi")
def travas_0dte(row, r_ok):
    """TRAVA (27/11/2026): nível que falha não é publicado, não é fixado, não vai para o histórico nem para a IA.
    O motivo fica em row['sem_dado_gld'] / row['cme']['sem_dado'] e no mi_status."""
    p = row["ouro"]; avisos = []
    motivo = ("sem contratos em aberto no GLD" if not row.get("abertos") else f"GLD parado desde {row['gld_parado']}" if row.get("gld_parado")
              else "sem o ouro do mesmo instante do GLD" if not r_ok else None)
    row["gld_ok"] = motivo is None
    if motivo:
        for k in GLD_CAMPOS: row[k] = None
        for k in ("perfil", "perfil_oi", "perfil_vol"): row[k] = []
        row["sem_dado_gld"] = motivo; avisos.append("GLD: " + motivo)
    else:
        def tira(ks, m):
            for k in ks: row[k] = None
            avisos.append("GLD: " + m)
        if row["call_wall"] is not None and row["call_wall"] < p * 0.999: tira(["call_wall"], "teto abaixo do preço")
        if row["put_wall"] is not None and row["put_wall"] > p * 1.001: tira(["put_wall"], "piso acima do preço")
        f = row.get("faixa")
        if f and (None in f or not f[0] <= p <= f[1]): tira(["faixa", "s1", "faixa_pct"], "faixa não contém o preço")
        if row["max_pain"] is not None and abs(row["max_pain"] / p - 1) > 0.10: tira(["max_pain"], "max pain a mais de 10% do preço")
    c = row.get("cme")
    if c:
        esp = base_vantage(dt.date.fromisoformat(row["vencimento"]))
        if abs(c["base"] - esp) > 3:
            for k in CME_CAMPOS: c[k] = None
            c["perfil"] = []; c["sem_dado"] = f"régua da CME desconta US$ {c['base']}, esperado US$ {esp}"; avisos.append("CME: " + c["sem_dado"])
        elif c.get("max_pain") is not None and abs(c["max_pain"] / p - 1) > 0.10:
            c["max_pain"] = None; avisos.append("CME: max pain a mais de 10% do preço")
    if not c and any(str(o.get("venc")) == row["vencimento"] for o in ler("ouro_cadeia.json")): avisos.append("CME: há cadeia para o vencimento, mas a conta falhou")
    if not row.get("preco_hora"): avisos.append("preço do ouro sem horário")
    if avisos:   # o GLD não aparece mais na tela (27/11/2026): falha só dele é informativa
        STATUS.append({"bloco": "Trava das opções do ouro", "ok": all(a.startswith("GLD") for a in avisos), "msg": "; ".join(avisos)[:300]})

def fotos_sombra(ant, agora, preco_ts, ouro, gld, cme):
    """GRAVAÇÃO EM SOMBRA (27/11/2026, Estratégias, aprovada 14h19): níveis para teste futuro; nada vai à tela, ao digest ou à IA.
    Uma foto na primeira coleta de cada hora (Brasília) com o ouro negociando. Devolve só as linhas novas."""
    hora = agora.astimezone(BRT).strftime("%Y-%m-%d %H")
    if preco_ts is None or agora.timestamp() - preco_ts > 30 * 60 or any(x["hora"].startswith(hora) for x in ant): return []
    base = {"hora": agora.astimezone(BRT).strftime("%Y-%m-%d %H:%M"), "epoch": int(agora.timestamp()), "xauusd": rnd(ouro, 2),
            "fonte_xauusd": "GC fev menos a régua datada"}
    out = []
    def poe(tipo, lado, nivel, original, conversao, venc, pregao, oi, parado, valido):
        if nivel is None: return
        out.append(base | {"tipo": tipo, "lado": lado, "nivel": rnd(nivel, 2), "original": rnd(original, 3), "conversao": conversao,
                           "vencimento": venc, "pregao_dado": pregao, "contratos_abertos": oi, "gld_parado": parado, "valido": bool(valido)})
    for lado, n, o in zip(("baixo", "cima"), gld["s1"] or (None, None), gld["original"]):
        poe("1s_gld", lado, n, o, {"razao": rnd(gld["r"], 5), "metodo": gld.get("metodo")}, gld["venc"], gld["pregao"], gld["abertos"], gld["parado"], gld["valido"])
    if cme:
        d = cme["desconto"]
        for lado, n in zip(("baixo", "cima"), cme["s1"] or (None, None)):
            poe("1s_cme", lado, n, None if n is None else n + d, {"desconto": d}, gld["venc"], cme["pregao"], cme["abertos"], gld["parado"], cme["valido"])
        f = cme["flip_f"]
        if f is not None:
            poe("flip_cme", "acima" if f - d >= ouro else "abaixo", f - d, f, {"desconto": d}, gld["venc"], cme["pregao"], cme["abertos"], gld["parado"], cme["valido"])
    return out

@bloco("Opções: limpeza de registros inválidos")
def b_limpa():
    """Marca registros gravados sem contratos em aberto (auditoria de 27/11/2026). O original vai para mi_invalidos.json."""
    guarda = ler("mi_invalidos.json"); ja = {(g["arquivo"], g["chave"]) for g in guarda}; motivo = "GLD sem contratos em aberto ou parado"
    def salva(arq, ch, reg):
        if (arq, ch) not in ja: guarda.append({"arquivo": arq, "chave": ch, "motivo": motivo, "registro": json.loads(json.dumps(reg))})
    di = ler("mi_diario_ouro.json")
    for x in di:
        m = x.get("manha") or {}; g = m.get("greg_gld") or {}
        if x["dia"] <= "2026-11-26" and g and not g.get("gex_usd_1pct") and not g.get("charm_usd_ate_venc"):
            salva("mi_diario_ouro", x["dia"], x)
            for k in ("regime_gld", "flip_gld", "teto_gld", "piso_gld", "faixa_pct", "pcr_gld_0dte", "greg_gld", "pin_gld"): m[k] = None
            m["gld_invalido"] = motivo
    save("mi_diario_ouro.json", di)
    ph = ler("mi_pcr_hist.json")
    for x in ph:
        if x["data"] == "2026-11-26" and "gld_total" in x:
            salva("mi_pcr_hist", x["data"], x)
            for k in ("gld_total", "gld_0dte", "gld_7d", "gld_30d", "gld_skew25"): x.pop(k, None)
            x["gld_invalido"] = "feriado nos EUA"
    save("mi_pcr_hist.json", ph)
    hi = ler("mi_0dte_hist.json")
    for i, x in enumerate(hi):
        if x["vencimento"] == "2026-11-27" and not x.get("fixo") and not x.get("pendente") and ("mi_0dte_hist", x["vencimento"]) not in ja:
            salva("mi_0dte_hist", x["vencimento"], x); hi[i] = {"vencimento": x["vencimento"], "pendente": True}
    save("mi_0dte_hist.json", hi)
    save("mi_invalidos.json", guarda)
b_limpa()

@bloco("0DTE ouro (GLD)")
def b_0dte():
    # opções do GLD que vencem hoje (ou no próximo pregão): faixa do dia pelo straddle, paredes, gamma flip e max pain,
    # convertidos para o preço do ouro (XAUUSD). Grava um retrato por dia para validar depois.
    NY = ZoneInfo("America/New_York"); ny = NOW.astimezone(NY)
    try: j = json.loads(get("https://cdn.cboe.com/api/global/delayed_quotes/options/GLD.json"))["data"]; j["_fonte"] = "Cboe"
    except Exception as e_cboe:   # Cboe bloqueou (403 desde 20–23/11/2026): usa o Yahoo e avisa no status
        j = gld_yahoo(); STATUS.append({"bloco": "0DTE: fonte do GLD", "ok": True, "msg": "Cboe recusou (" + str(e_cboe)[:60] + "); usando Yahoo"})
    S = j["current_price"]; ops = []
    # fora do pregão regular a Cboe mostra preço de pré/pós-mercado em current_price, mas last_trade_time continua o do fechamento:
    # nesse caso usa o FECHAMENTO oficial, para casar com o ouro do mesmo instante (razão GLD → ouro mais abaixo)
    try:
        if (NOW.astimezone(ZoneInfo("America/New_York")) - dt.datetime.fromisoformat(j.get("last_trade_time")).replace(tzinfo=ZoneInfo("America/New_York"))).total_seconds() > 20 * 60 and j.get("close"): S = j["close"]
    except Exception: pass
    for x in j["options"]:
        o = x["option"]; ops.append({"venc": dt.date(2000 + int(o[3:5]), int(o[5:7]), int(o[7:9])), "tipo": o[9], "k": int(o[10:]) / 1000,
                                     "oi": x["open_interest"] or 0, "vol": x["volume"] or 0, "iv": x["iv"] or 0,
                                     "mid": ((x["bid"] or 0) + (x["ask"] or 0)) / 2 if (x["bid"] or 0) > 0 and (x["ask"] or 0) > 0 else (x.get("last_trade_price") or 0),   # sem compra/venda: último negócio
                                     "delta": x.get("delta") or 0})
    hoje = ny.date() if ny.hour < 16 else ny.date() + dt.timedelta(days=1)
    venc = min(v for v in {o["venc"] for o in ops} if v >= hoje)
    ch = [o for o in ops if o["venc"] == venc]
    fim = dt.datetime.combine(venc, dt.time(16), NY); T = max((fim - ny).total_seconds(), 1800) / (365 * 86400)
    def gama(Sx, o):
        if o["iv"] <= 0: return 0
        d1 = (math.log(Sx / o["k"]) + o["iv"] ** 2 / 2 * T) / (o["iv"] * math.sqrt(T))
        return math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) / (Sx * o["iv"] * math.sqrt(T))
    def gex(Sx):   # convenção de mercado: dealers vendidos em puts e comprados em calls dos clientes → call +, put −
        return sum((1 if o["tipo"] == "C" else -1) * gama(Sx, o) * o["oi"] * 100 * Sx * Sx * 0.01 for o in ch)   # só contratos em aberto (24/11: com o volume do dia o flip balançava a cada coleta)
    # conversão GLD → ouro: razão do MOMENTO do último negócio do GLD. Fora do pregão do GLD (noite/fim de semana) o ouro segue andando;
    # usar o ouro de agora deslocava todos os níveis (ex.: dom 16/11: ~US$ 38). Com a razão travada, os níveis ficam fixos no preço do ouro
    # e o gamma (regime e flip) é recalculado com o ouro ao vivo levado para a escala do GLD.
    c = closes(P["XAUUSD"]); ouro = c[max(c)]; parado = False; r = None; px5 = []; preco_hora = None; metodo = "um instante"
    try:
        res = json.loads(get("https://query2.finance.yahoo.com/v8/finance/chart/GC%3DF?range=5d&interval=5m"))["chart"]["result"][0]
        px5 = [(t, v) for t, v in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if v is not None]
        tp_ = res.get("meta", {}).get("regularMarketTime") or px5[-1][0]
        preco_hora = dt.datetime.fromtimestamp(tp_, ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M")
    except Exception as e: STATUS.append({"bloco": "0DTE preço do ouro", "ok": False, "msg": str(e)[:120]})
    try:
        tl = dt.datetime.fromisoformat(j.get("last_trade_time")).replace(tzinfo=NY)
        if (ny - tl).total_seconds() > 20 * 60: parado = tl.strftime("%d/%m %H:%M")
        px = [(t, v) for t, v in px5 if t <= tl.timestamp()]
        if px and tl.timestamp() - px[-1][0] < 3 * 3600: r = px[-1][1] * SPOT.get("fator_intra", SPOT["fator"]) / S   # ouro do MESMO instante do GLD
        if r is not None:   # um instante só oscila ±US$ 5 (barra de 5 min contra cotação atrasada): usa a mediana do último pregão
            try:
                m_ = razao_gld(barras_5m("GLD"), barras_5m(REGUA["contrato"] + ".CMX"), tl.timestamp())
                if m_:
                    r, metodo = m_[0], f"mediana de {m_[1]} barras"
                    if m_[2] > 0.0015: STATUS.append({"bloco": "0DTE razão GLD", "ok": True, "msg": f"razão do GLD oscilando {m_[2] * 100:.2f}% no pregão"})
            except Exception as e: STATUS.append({"bloco": "0DTE razão GLD", "ok": True, "msg": "sem a mediana, usando o instante: " + str(e)[:80]})
    except Exception as e: STATUS.append({"bloco": "0DTE razão GLD", "ok": False, "msg": str(e)[:120]})
    r_ok = r is not None
    if r is None: r = ouro / S
    Sv = ouro / r   # ouro ao vivo na escala do GLD
    try:   # GLD complementar das paredes (27/11 11h28): 1 foto por dia, só com pregão aberto (10h às 16h NY), contratos em aberto e GLD não parado
        if ny.weekday() < 5 and 10 <= ny.hour < 16 and r_ok and not parado:
            ant_ = ler("mi_gld_oi.json"); mens = ler("ouro_mensal.json")
            if mens and (not ant_ or ant_[0].get("dia") != ny.date().isoformat() or (metodo != "um instante" and not ant_[0].get("metodo"))):
                lim = dt.date.fromisoformat(mens[0]["venc"]); tot = {}; vs = set()
                for o in ops:
                    if ny.date() <= o["venc"] <= lim and o["oi"] > 0:
                        tot.setdefault(o["k"], [0, 0])[0 if o["tipo"] == "C" else 1] += int(o["oi"]); vs.add(o["venc"])
                if tot: save("mi_gld_oi.json", [{"dia": ny.date().isoformat(), "hora_ny": ny.strftime("%H:%M"), "hora": NOW.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M"),
                                                   "r": rnd(r, 5), "metodo": None if metodo == "um instante" else metodo, "gld": rnd(S, 2), "ate": lim.isoformat(), "vencimentos": len(vs), "fonte": j.get("_fonte", "Cboe"),
                                                   "linhas": [[k, c_, p_] for k, (c_, p_) in sorted(tot.items())]}])
    except Exception as e: STATUS.append({"bloco": "Paredes: foto do GLD", "ok": False, "msg": str(e)[:120]})
    grade = [Sv * (1 + i / 1000) for i in range(-40, 41)]; g = [gex(x) for x in grade]
    flip = None
    for i in range(1, len(grade)):
        if (g[i - 1] < 0) != (g[i] < 0): flip = grade[i] if flip is None or abs(grade[i] - Sv) < abs(flip - Sv) else flip
    ks = sorted({o["k"] for o in ch}); atm = min(ks, key=lambda k: abs(k - S))
    # straddle no dinheiro; se faltar preço no strike mais perto, usa o próximo strike que tenha call e put com preço
    strad = 0
    for kx in sorted(ks, key=lambda k: abs(k - S))[:4]:
        c_ = [o["mid"] for o in ch if o["k"] == kx and o["tipo"] == "C" and o["mid"] > 0]; p_ = [o["mid"] for o in ch if o["k"] == kx and o["tipo"] == "P" and o["mid"] > 0]
        if c_ and p_: strad = c_[0] + p_[0]; break
    faixa_ok = 0.001 <= strad / S <= 0.05   # faixa absurda (sem preço ou erro da fonte) não entra no gráfico nem no retrato
    def peso(tp): 
        m = {}
        for o in ch:
            if o["tipo"] == tp: m[o["k"]] = m.get(o["k"], 0) + o["oi"] + o["vol"]
        return m
    cw, pw = peso("C"), peso("P")
    cwo = {o["k"]: sum(x["oi"] for x in ch if x["k"] == o["k"] and x["tipo"] == "C") for o in ch}; pwo = {o["k"]: sum(x["oi"] for x in ch if x["k"] == o["k"] and x["tipo"] == "P") for o in ch}   # teto/piso: só em aberto
    dor = {k: sum(max(0, k - o["k"]) * o["oi"] for o in ch if o["tipo"] == "C") + sum(max(0, o["k"] - k) * o["oi"] for o in ch if o["tipo"] == "P") for k in ks}
    conv = lambda v: rnd(v * r, 1) if v is not None else None
    lado = lambda m, f: max((k for k in m if f(k) and m[k] > 0 and abs(k / Sv - 1) <= 0.03), key=lambda k: m[k], default=None)
    row = {"vencimento": venc.isoformat(), "atualizado": ny.strftime("%H:%M") + " NY", "gld": rnd(S, 2), "ouro": rnd(ouro, 1),
           "contratos_hoje": int(sum(o["vol"] for o in ch)), "abertos": int(sum(o["oi"] for o in ch)),
           "faixa_pct": rnd(strad / S * 100, 2), "faixa": [conv(S - strad), conv(S + strad)],
           "s1": [conv(S - 1.25 * strad), conv(S + 1.25 * strad)],   # straddle ≈ 0,8σ → 1σ ≈ 1,25 × straddle
           "call_wall": conv(lado(cwo, lambda k: k >= Sv)), "put_wall": conv(lado(pwo, lambda k: k <= Sv)),
           "gamma_flip": conv(flip), "max_pain": conv(min(dor, key=dor.get)) if dor else None,
           "preco_hora": preco_hora, "gld_parado": parado, "regime": "gamma positivo (mercado tende a segurar/voltar)" if gex(Sv) > 0 else "gamma negativo (movimentos tendem a acelerar)",
           "perfil": [[conv(k), int(cw.get(k, 0)), int(pw.get(k, 0))] for k in ks if abs(k / Sv - 1) <= 0.03],
           "perfil_oi": [[conv(k), int(sum(o["oi"] for o in ch if o["k"] == k and o["tipo"] == "C")), int(sum(o["oi"] for o in ch if o["k"] == k and o["tipo"] == "P"))] for k in ks if abs(k / Sv - 1) <= 0.03],
           "perfil_vol": [[conv(k), int(sum(o["vol"] for o in ch if o["k"] == k and o["tipo"] == "C")),
                           int(sum(o["vol"] for o in ch if o["k"] == k and o["tipo"] == "P"))] for k in ks if abs(k / Sv - 1) <= 0.03]}
    try:   # gregas D+0 do GLD (contratos em aberto, não volume: o que importa é o que VENCE hoje, aberto quando for) e strike mais carregado
        row["greg_gld"] = gregas([(o["k"], o["tipo"], o["oi"], o["iv"], 100) for o in ch], Sv, T) | {"escala": "GLD", "r": rnd(r, 4)}
        toi = {}
        for o in ch: toi[o["k"]] = toi.get(o["k"], 0) + o["oi"]
        row["pin_gld"] = conv(max((k for k in toi if toi[k] > 0 and abs(k / Sv - 1) <= 0.03), key=toi.get, default=None))
    except Exception as e: STATUS.append({"bloco": "0DTE gregas GLD", "ok": False, "msg": str(e)[:120]})
    # mesma análise com as opções de ouro da CME do mesmo vencimento (contratos em aberto do fechamento anterior, tarefa noturna)
    # mesma análise com as opções de ouro da CME do mesmo vencimento (ajuste e contratos em aberto do pregão anterior, PDF do boletim)
    cme = [o for o in ler("ouro_cadeia.json") if str(o.get("venc")) == venc.isoformat() and o.get("settle") not in (None, "")]
    if cme:
        try:
            fut = float(cme[0].get("futuro") or ouro); pg = dt.date.fromisoformat(cme[0]["data_pregao"])
            # strikes da CME estão no preço do futuro subjacente (F). O preço do ouro do painel é o GC=F (futuro ativo no Yahoo),
            # então converte pela MESMA régua: GC=F no horário do ajuste (13h30 NY do pregão) ÷ F. Antes convertia para o à vista
            # (−US$ 20) e os níveis da CME ficavam deslocados em relação ao preço e ao GLD (corrigido 16/11/2026). Também segue certo
            # quando o GC=F troca de contrato (dez → fev).
            base = None
            V = SPOT.get("base_intra", SPOT["base_usd"])
            # opção sobre o MESMO contrato do GC=F (preço no ajuste a menos de 0,4%): desconta só a régua medida (a paridade é o preço do ajuste);
            # contrato diferente: soma a diferença entre os dois no ajuste
            base_cme = lambda gc_aj: (fut - V) / fut if abs(gc_aj / fut - 1) < 0.004 else (gc_aj - V) / fut
            try:
                q = json.loads(get("https://query2.finance.yahoo.com/v8/finance/chart/GC%3DF?range=10d&interval=5m"))["chart"]["result"][0]
                alvo = dt.datetime.combine(pg, dt.time(13, 30), NY).timestamp()
                px = [(t, v) for t, v in zip(q["timestamp"], q["indicators"]["quote"][0]["close"]) if v is not None and t <= alvo - 300]
                if px and alvo - px[-1][0] < 3600: base = base_cme(px[-1][1])   # GC no ajuste → à vista
                # troca de contrato (25/11/2026): o Yahoo trocou o GC=F de dez. para fev. na madrugada, mas o histórico de ontem ainda é dez.
                # (dif. de ~US$ 29 nos níveis). Acha o contrato que o GC=F é AGORA e usa o preço DELE no horário do ajuste.
                try:
                    agora_gc = q["indicators"]["quote"][0]["close"]; agora_gc = [v for v in agora_gc if v is not None][-1]
                    cods = ["G", "J", "M", "Q", "V", "Z"]; d0 = dt.date.today(); cand = []
                    for i in range(0, 15):
                        m = (d0.month - 1 + i) % 12 + 1; y = d0.year + (d0.month - 1 + i) // 12
                        if m % 2 == 0 and len(cand) < 3: cand.append(f"GC{cods[m // 2 - 1]}{str(y)[2:]}.CMX")
                    melhor = None
                    for sy in cand:
                        try:
                            qq = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{sy}?range=10d&interval=5m"))["chart"]["result"][0]
                            cl = list(zip(qq["timestamp"], qq["indicators"]["quote"][0]["close"])); cl = [(t, v) for t, v in cl if v is not None]
                            ult = cl[-1][1]; at = [(t, v) for t, v in cl if t <= alvo - 300]
                            if at and alvo - at[-1][0] < 3600 and (melhor is None or abs(ult - agora_gc) < melhor[0]): melhor = (abs(ult - agora_gc), at[-1][1], sy)
                        except Exception: pass
                    if melhor and melhor[0] < 8:
                        b2 = base_cme(melhor[1])
                        if base is None or abs(b2 - base) > 1e-4: STATUS.append({"bloco": "0DTE CME contrato do GC", "ok": True, "msg": f"régua pelo {melhor[2]} (GC=F atual)"})
                        base = b2
                except Exception as e: STATUS.append({"bloco": "0DTE CME contrato do GC", "ok": False, "msg": str(e)[:120]})
            except Exception as e: STATUS.append({"bloco": "0DTE CME régua", "ok": False, "msg": str(e)[:120]})
            if base is None: base = (fut - V) / fut   # reserva: sem o preço do ajuste, trata como o mesmo contrato
            desc = fut * (1 - base)   # desconto fixo em US$: nível = strike - desc (em razão, strikes longe do futuro saíam ~US$ 2 errados)
            cv = lambda k: rnd(k - desc, 1) if k is not None else None
            cc, pp, setl = {}, {}, {}
            for o in cme:
                k = float(o["strike"]); c = str(o["tipo"]).startswith("C")
                (cc if c else pp)[k] = (cc if c else pp).get(k, 0) + (o.get("oi") or 0); setl[(k, "C" if c else "P")] = float(o["settle"])
            kk = sorted(set(cc) | set(pp))
            dor2 = {k: sum(max(0, k - x) * n for x, n in cc.items()) + sum(max(0, x - k) * n for x, n in pp.items()) for k in kk}
            sp = ouro + desc   # ouro à vista levado para a escala do futuro
            perto = lambda m, f: max((k for k in m if f(k) and m[k] > 0 and abs(k / sp - 1) <= 0.03), key=lambda k: m[k], default=None)
            # faixa do dia: straddle no dinheiro do ajuste anterior (vale para o dia inteiro do vencimento)
            atm = min((k for k in kk if (k, "C") in setl and (k, "P") in setl), key=lambda k: abs(k - fut), default=None)
            strad = setl[(atm, "C")] + setl[(atm, "P")] if atm else None
            # gamma flip: vol. implícita de cada opção pelo ajuste (Black-76) e exposição dos bancos com os contratos em aberto
            fimv = dt.datetime.combine(venc, dt.time(13, 30), NY); T0 = max((fimv - dt.datetime.combine(pg, dt.time(13, 30), NY)).total_seconds(), 3600) / (365 * 86400)
            Nn = st.NormalDist()
            def b76(K, cp, prem):
                lo, hi = 0.01, 3.0
                for _ in range(50):
                    sg = (lo + hi) / 2; d1 = (math.log(fut / K) + sg * sg * T0 / 2) / (sg * math.sqrt(T0)); d2 = d1 - sg * math.sqrt(T0)
                    pr = fut * Nn.cdf(d1) - K * Nn.cdf(d2) if cp == "C" else K * Nn.cdf(-d2) - fut * Nn.cdf(-d1)
                    lo, hi = (sg, hi) if pr < prem else (lo, sg)
                return sg
            opc = [(k, cp, n, b76(k, cp, setl[(k, cp)])) for cp, m in (("C", cc), ("P", pp)) for k, n in m.items() if n > 0 and (k, cp) in setl and setl[(k, cp)] > 0.1]
            Tn = max((fimv - ny).total_seconds(), 1800) / (365 * 86400)
            def gx(S):
                tot = 0
                for k, cp, n, iv in opc:
                    d1 = (math.log(S / k) + iv * iv / 2 * Tn) / (iv * math.sqrt(Tn)); tot += (1 if cp == "C" else -1) * math.exp(-d1 * d1 / 2) / (S * iv * math.sqrt(Tn)) * n
                return tot
            gr = [sp * (1 + i / 1000) for i in range(-80, 81)]; gv = [gx(x) for x in gr]; flip2 = None   # ±8%: com ±4% o flip sumia com o ouro longe do ajuste
            for i in range(1, len(gr)):
                if (gv[i - 1] < 0) != (gv[i] < 0): flip2 = gr[i] if flip2 is None or abs(gr[i] - sp) < abs(flip2 - sp) else flip2
            try:
                greg_cme = gregas([(k, cp, n, iv, 100) for k, cp, n, iv in opc], sp, Tn)
                toi2 = {k: cc.get(k, 0) + pp.get(k, 0) for k in kk}
                pin_cme = cv(max((k for k in toi2 if toi2[k] > 0 and abs(k / sp - 1) <= 0.03), key=toi2.get, default=None))
                c5 = sum(n for k, n in cc.items() if abs(k / fut - 1) <= 0.05); p5 = sum(n for k, n in pp.items() if abs(k / fut - 1) <= 0.05)   # ±5%, como antes da cadeia inteira
                pcr_cme = rnd(p5 / c5, 3) if c5 else None
            except Exception: greg_cme = pin_cme = pcr_cme = None
            row["cme"] = {"pregao": pg.isoformat(), "abertos": int(sum(cc.values()) + sum(pp.values())), "futuro": fut, "base": rnd(fut - fut * base, 1),
                          "call_wall": cv(perto(cc, lambda k: k >= sp)), "put_wall": cv(perto(pp, lambda k: k <= sp)),
                          "max_pain": cv(min(dor2, key=dor2.get)) if dor2 else None, "gamma_flip": cv(flip2), "gamma_flip_f": rnd(flip2, 1),
                          "faixa": [cv(fut - strad), cv(fut + strad)] if strad else None, "faixa_pct": rnd(strad / fut * 100, 2) if strad else None,
                          "s1": [cv(fut - 1.25 * strad), cv(fut + 1.25 * strad)] if strad else None,
                          "regime": ("gamma positivo" if gx(sp) > 0 else "gamma negativo") if opc else None,
                          "greg": greg_cme, "pin": pin_cme, "pcr_oi": pcr_cme,
                          # contratos em aberto por strike (convertido para o à vista), para as barras de "em aberto" do gráfico
                          "perfil": [[cv(k), int(cc.get(k, 0)), int(pp.get(k, 0))] for k in kk if abs(k / sp - 1) <= 0.03 and (cc.get(k, 0) or pp.get(k, 0))]}
        except Exception as e: STATUS.append({"bloco": "0DTE CME", "ok": False, "msg": str(e)[:120]})
    bruto = json.loads(json.dumps({"s1": row["s1"], "abertos": row["abertos"], "cme": row.get("cme")}))   # antes das travas: só para a sombra
    travas_0dte(row, r_ok)
    try:
        cb = bruto["cme"]; cm = None
        if cb:
            cm = {"desconto": cb["base"], "s1": cb["s1"], "flip_f": cb.get("gamma_flip_f"), "pregao": cb["pregao"], "abertos": cb["abertos"],
                  "valido": cb["abertos"] > 0 and abs(cb["base"] - base_vantage(venc)) <= 3}
        s1g = bruto["s1"] if bruto["s1"] and None not in bruto["s1"] and bruto["s1"][0] < bruto["s1"][1] else None
        # preço no GLD tirado do próprio nível: a conta da CME reaproveita a variável do straddle (1ª foto de 27/11 14h47 saiu com "original" errado)
        gl = {"s1": s1g, "original": [v / r for v in s1g] if s1g else (None, None), "r": r, "metodo": metodo, "venc": venc.isoformat(),
              "pregao": str(j.get("last_trade_time"))[:10], "abertos": bruto["abertos"], "parado": parado,
              "valido": r_ok and not parado and bruto["abertos"] > 0 and faixa_ok}
        ant_s = ler("mi_niveis_sombra.json")   # arquivo de teste: só acrescenta, nunca reescreve nem corta linha
        save("mi_niveis_sombra.json", ant_s + fotos_sombra(ant_s, NOW, tp_ if preco_hora else None, ouro, gl, cm))
    except Exception as e: STATUS.append({"bloco": "Níveis em sombra", "ok": False, "msg": str(e)[:120]})
    gld_ok = row["gld_ok"]; faixa_ok = faixa_ok and gld_ok
    # NÍVEIS FIXOS DO DIA (24/11/2026, pedido do dono: teto, piso, flip e faixa mudavam a cada coleta e tiravam a credibilidade).
    # 9h30–10h NY: calibra (mediana das coletas, que descarta cotação ruim da abertura); a partir das 10h NY fixa até o vencimento.
    # Fora do pregão: valores provisórios (ainda não fixos). O que continua ao vivo: preço, regime de gamma agora, barras e volume.
    try:
        FXd = (ler("mi_0dte_fixo.json") or [{}])[0]; vk = venc.isoformat(); est = FXd.get(vk) or {"amostras": [], "fixo": None}
        mnt = ny.hour * 60 + ny.minute; hhmm = ny.strftime("%H:%M"); dia_ok = ny.weekday() < 5 and venc == ny.date() and gld_ok and faixa_ok
        cm_ = row.get("cme") or {}
        amostra = {"t": hhmm, "call_wall": row["call_wall"], "put_wall": row["put_wall"], "gamma_flip": row["gamma_flip"], "max_pain": row["max_pain"],
                   "faixa": row["faixa"], "s1": row["s1"], "faixa_pct": row["faixa_pct"], "cme_flip": cm_.get("gamma_flip")}
        def mediana(lst):
            v = [x for x in lst if x is not None]; return rnd(st.median(v), 2) if v else None
        def consolida(am):
            o_ = {k: mediana([a_[k] for a_ in am]) for k in ("call_wall", "put_wall", "gamma_flip", "max_pain", "faixa_pct", "cme_flip")}
            for k in ("faixa", "s1"): o_[k] = [mediana([a_[k][i] for a_ in am if a_.get(k)]) for i in (0, 1)]
            return o_
        row["vivo"] = {k: row[k] for k in ("call_wall", "put_wall", "gamma_flip", "max_pain", "faixa", "s1")} | {"cme_flip": cm_.get("gamma_flip")}
        uso = None; row["fixacao"] = "provisório até as 10:00 NY"
        if not gld_ok: row["fixacao"] = "sem dado"
        if dia_ok and 9 * 60 + 30 <= mnt < 10 * 60:
            if not any(a_["t"] == hhmm for a_ in est["amostras"]): est["amostras"].append(amostra)
            uso = consolida(est["amostras"]); row["fixacao"] = "calibrando até as 10:00 NY"
        elif dia_ok and 10 * 60 <= mnt <= 16 * 60 + 15:
            if est["fixo"] is None:
                est["fixo"] = consolida(est["amostras"] + [amostra]); est["fixado_em"] = hhmm
            uso = est["fixo"]; row["fixacao"] = "fixo desde " + est["fixado_em"] + " NY"
        elif venc == ny.date() and est.get("fixo") and mnt >= 10 * 60: uso = est["fixo"]; row["fixacao"] = "fixo desde " + est["fixado_em"] + " NY"   # GLD falhou depois de fixar: o fixo vale
        if uso:
            for k in ("call_wall", "put_wall", "gamma_flip", "max_pain", "faixa", "s1", "faixa_pct"):
                if uso.get(k) is not None and (not isinstance(uso[k], list) or None not in uso[k]): row[k] = uso[k]
        # flip da CME: fixo desde o boletim (a 1ª conta depois que o PDF chega); guardado na escala do futuro, para seguir a régua do dia
        if cm_ and cm_.get("pregao"):
            ck = f"cme2|{vk}|{cm_['pregao']}"; d_ = cm_["base"]
            if ck not in FXd and cm_.get("gamma_flip_f") is not None: FXd[ck] = cm_["gamma_flip_f"]
            if ck in FXd: row["cme"]["gamma_flip"] = rnd(FXd[ck] - d_, 1)
        if uso and uso.get("faixa"):   # com nível fixo em uso, o GLD volta a ser válido
            row["gld_ok"] = True; row.pop("sem_dado_gld", None)
        FXd[vk] = est
        for k_ in [k for k in FXd if k.startswith("cme|")]: FXd.pop(k_)   # formato antigo (régua errada)
        for pre_ in (lambda k: k[:1].isdigit(), lambda k: k.startswith("cme2|")):
            for k_ in sorted(k for k in FXd if pre_(k))[:-6]: FXd.pop(k_)
        save("mi_0dte_fixo.json", [FXd])
    except Exception as e: STATUS.append({"bloco": "0DTE níveis fixos", "ok": False, "msg": str(e)[:120]})
    for x_ in (row, row.get("cme") or {}): x_.pop("gamma_flip_f", None)
    save("mi_0dte.json", [row])
    # histórico do dia (um ponto por coleta) para o gráfico; zera quando muda o vencimento
    # só pontos do PRÓPRIO dia do vencimento (antes, depois das 16h o vencimento seguinte recebia pontos da tarde anterior)
    dia = [d for d in ler("mi_0dte_dia.json") if d.get("v") == row["vencimento"] and d.get("d", row["vencimento"]) == row["vencimento"] and (d.get("d") or d.get("t", "") < "16:00")]
    if ny.date().isoformat() == row["vencimento"] and 9 * 60 + 30 <= ny.hour * 60 + ny.minute <= 16 * 60 + 15 and ny.weekday() < 5 and not any(d.get("t") == ny.strftime("%H:%M") for d in dia):
        dia.append({"v": row["vencimento"], "d": ny.date().isoformat(), "t": ny.strftime("%H:%M"), "p": row["ouro"], "cw": row["call_wall"], "pw": row["put_wall"],
                    "gf": row["gamma_flip"], "mp": row["max_pain"], "s1": row["s1"] if faixa_ok else None,
                    "cwv": (row.get("vivo") or {}).get("call_wall"), "pwv": (row.get("vivo") or {}).get("put_wall"), "gfv": (row.get("vivo") or {}).get("gamma_flip")})
    dia.sort(key=lambda d: d.get("t", ""))
    save("mi_0dte_dia.json", dia[-200:] or [{"v": row["vencimento"]}])
    hist = {h["vencimento"]: h for h in ler("mi_0dte_hist.json")}
    h = hist.get(row["vencimento"]) or ({k: row[k] for k in ("vencimento", "faixa", "faixa_pct", "call_wall", "put_wall", "gamma_flip", "max_pain", "regime")} if faixa_ok else None)
    if h is None: h = {"vencimento": row["vencimento"], "pendente": True}   # 1º retrato só com faixa válida
    if h.get("pendente") and faixa_ok: h = {k: row[k] for k in ("vencimento", "faixa", "faixa_pct", "call_wall", "put_wall", "gamma_flip", "max_pain", "regime")}
    if str(row.get("fixacao", "")).startswith("fixo") and not h.get("fixo") and faixa_ok:   # níveis fixos das 10h NY substituem o retrato provisório
        h = {k: row[k] for k in ("vencimento", "faixa", "faixa_pct", "call_wall", "put_wall", "gamma_flip", "max_pain", "regime")} | {"fixo": True, "fixacao": row["fixacao"]}
        if "cme" in hist.get(row["vencimento"], {}): h["cme"] = hist[row["vencimento"]]["cme"]
    if h.get("pendente"): h.pop("cme", None)   # sem retrato do GLD ainda: o da CME acompanha o boletim atual
    h["ultimo_ouro"] = row["ouro"]   # o primeiro retrato do dia fica; o preço vai sendo atualizado até o vencimento
    if row.get("cme") and "cme" not in h:   # retrato da CME do mesmo vencimento, para comparar qual fonte acerta mais
        h["cme"] = {k: row["cme"].get(k) for k in ("faixa", "faixa_pct", "call_wall", "put_wall", "gamma_flip", "max_pain", "pregao")}
    hist[row["vencimento"]] = h
    save("mi_0dte_hist.json", sorted(hist.values(), key=lambda x: x["vencimento"])[-500:])
    # put/call diário (volume e contratos em aberto, total e de curto prazo) do GLD e da CME, para testar se antecipa direção.
    # Um registro por pregão; a última coleta do dia sobrescreve (volume do dia completo). Teste após ~6 meses.
    def pc(lst):
        f = lambda tp, k: sum(o[k] for o in lst if o["tipo"] == tp)
        cv, pv, co, po = f("C", "vol"), f("P", "vol"), f("C", "oi"), f("P", "oi")
        return {"c_vol": int(cv), "p_vol": int(pv), "c_oi": int(co), "p_oi": int(po),
                "pcr_vol": rnd(pv / cv, 3) if cv else None, "pcr_oi": rnd(po / co, 3) if co else None}
    if ny.weekday() < 5 and 9 * 60 + 30 <= ny.hour * 60 + ny.minute <= 16 * 60 + 15:   # até o fechamento: preço = fechamento
        d0 = ny.date()
        rec = {"data": d0.isoformat(), "hora": ny.strftime("%H:%M"), "gld": rnd(S, 2), "ouro": rnd(ouro, 1), "fonte_gld": j.get("_fonte"),
               "gld_total": pc(ops), "gld_0dte": pc([o for o in ops if o["venc"] == d0]),
               "gld_7d": pc([o for o in ops if 0 <= (o["venc"] - d0).days <= 7]),
               "gld_30d": pc([o for o in ops if 0 <= (o["venc"] - d0).days <= 30])}
        gld_pc = row["abertos"] > 0 and not parado   # sem contratos em aberto ou GLD parado (feriado): grava só a CME
        # skew 25-delta (vol. da put 25Δ − vol. da call 25Δ, em pontos) do vencimento mais perto de 30 dias
        vs = [v for v in {o["venc"] for o in ops} if (v - d0).days >= 7]
        if vs and gld_pc:
            v30 = min(vs, key=lambda v: abs((v - d0).days - 30)); s30 = [o for o in ops if o["venc"] == v30 and o["iv"] > 0 and o["delta"]]
            pc25 = min((o for o in s30 if o["tipo"] == "P"), key=lambda o: abs(abs(o["delta"]) - 0.25), default=None)
            cc25 = min((o for o in s30 if o["tipo"] == "C"), key=lambda o: abs(o["delta"] - 0.25), default=None)
            if pc25 and cc25: rec["gld_skew25"] = {"venc": v30.isoformat(), "skew": rnd((pc25["iv"] - cc25["iv"]) * 100, 2),
                                                   "iv_put": rnd(pc25["iv"] * 100, 2), "iv_call": rnd(cc25["iv"] * 100, 2)}
        cad = ler("ouro_cadeia.json")
        if cad:   # CME (tarefa noturna): séries de 0–2 dias úteis + 1ª semanal, pregão anterior
            cm = [{"tipo": str(o.get("tipo", ""))[:1].upper(), "oi": float(o.get("oi") or 0),
                   "vol": float(o.get("volume") or o.get("vol") or 0)} for o in cad if abs(float(o["strike"]) / float(o["futuro"]) - 1) <= 0.05]   # ±5%, série comparável
            rec["cme_curto"] = pc(cm) | {"pregao": cad[0].get("data_pregao")}
            try:   # skew 25Δ da CME na 1ª semanal (≥ 3 dias): vol. implícita pelo settle (Black-76)
                pg = dt.date.fromisoformat(cad[0]["data_pregao"])
                v = min(o["venc"] for o in cad if sum(1 for i in range(1, (dt.date.fromisoformat(o["venc"]) - pg).days + 1) if (pg + dt.timedelta(i)).weekday() < 5) >= 3)
                ln = [o for o in cad if o["venc"] == v and o.get("delta") not in (None, "") and o.get("settle") not in (None, "")]
                T = (dt.date.fromisoformat(v) - pg).days / 365; F = float(ln[0]["futuro"])
                def b76(K, cp, prem):
                    lo, hi = 0.01, 3.0
                    for _ in range(60):
                        sg = (lo + hi) / 2; d1 = (math.log(F / K) + sg * sg * T / 2) / (sg * math.sqrt(T)); d2 = d1 - sg * math.sqrt(T); N = st.NormalDist().cdf
                        pr = F * N(d1) - K * N(d2) if cp == "C" else K * N(-d2) - F * N(-d1)
                        lo, hi = (sg, hi) if pr < prem else (lo, sg)
                    return sg * 100
                pp_ = min((o for o in ln if str(o["tipo"])[0].upper() == "P"), key=lambda o: abs(abs(float(o["delta"])) - 0.25))
                cc_ = min((o for o in ln if str(o["tipo"])[0].upper() == "C"), key=lambda o: abs(abs(float(o["delta"])) - 0.25))
                ip, ic = b76(float(pp_["strike"]), "P", float(pp_["settle"])), b76(float(cc_["strike"]), "C", float(cc_["settle"]))
                rec["cme_skew25"] = {"venc": v, "skew": rnd(ip - ic, 2), "iv_put": rnd(ip, 2), "iv_call": rnd(ic, 2)}
            except Exception: pass
        if not gld_pc:
            for k_ in ("gld_total", "gld_0dte", "gld_7d", "gld_30d"): rec.pop(k_, None)
            rec["gld_invalido"] = row.get("sem_dado_gld") or "GLD parado"
        ph = {h["data"]: h for h in ler("mi_pcr_hist.json")}
        if gld_pc or "gld_total" not in ph.get(rec["data"], {}): ph[rec["data"]] = rec   # não apaga um registro bom do mesmo dia
        save("mi_pcr_hist.json", sorted(ph.values(), key=lambda x: x["data"])[-2000:])
    # DIÁRIO DO OURO (16/11/2026, pedido do dono): para testar se as opções antecipam dia de PING-PONG (lado a lado, bom para
    # o robô de compra e venda) × dia de TENDÊNCIA, e o LADO do dia. De manhã (1ª coleta com o GLD aberto, 9h30–10h30 NY) grava o
    # estado das opções; depois das 17h NY completa com o que o dia fez (régua da Vantage). Teste pré-registrado com ~60 dias.
    try:
        di = {x["dia"]: x for x in ler("mi_diario_ouro.json")}; hoje_s = ny.date().isoformat()
        if ny.weekday() < 5 and 10 * 60 <= ny.hour * 60 + ny.minute <= 10 * 60 + 30 and hoje_s not in di and gld_ok and row.get("regime") and not parado and str(row.get("fixacao", "")).startswith("fixo"):   # 24/11: níveis fixos das 10h NY (OI); antes, 1ª coleta 9h30 com OI+volume
            cm = row.get("cme") or {}
            di[hoje_s] = {"dia": hoje_s, "manha": {"hora": ny.strftime("%H:%M"), "ouro": row["ouro"], "regime_gld": (row["regime"] or "")[:14] or None,
                          "flip_gld": row["gamma_flip"], "teto_gld": row["call_wall"], "piso_gld": row["put_wall"], "faixa_pct": row["faixa_pct"],
                          "regime_cme": cm.get("regime"), "flip_cme": cm.get("gamma_flip"), "teto_cme": cm.get("call_wall"), "piso_cme": cm.get("put_wall"),
                          "pcr_gld_0dte": (rec.get("gld_0dte") or {}).get("pcr_oi") if "rec" in dir() else None,
                          "greg_gld": row.get("greg_gld"), "pin_gld": row.get("pin_gld"),
                          "greg_cme": cm.get("greg"), "pin_cme": cm.get("pin"), "pcr_cme_0dte": cm.get("pcr_oi"), "venc_cme": bool(cm)}}
        aberto = [x for x in di.values() if "fim" not in x and x["dia"] < hoje_s or ("fim" not in x and x["dia"] == hoje_s and ny.hour >= 17)]
        if aberto:
            q = json.loads(get("https://query2.finance.yahoo.com/v8/finance/chart/GC%3DF?range=10d&interval=1h"))["chart"]["result"][0]
            qq = q["indicators"]["quote"][0]; fz = SPOT.get("fator_intra", SPOT["fator"])
            bars = [(dt.datetime.fromtimestamp(t, NY), o * fz, h * fz, l * fz, c * fz) for t, o, h, l, c in zip(q["timestamp"], qq["open"], qq["high"], qq["low"], qq["close"]) if None not in (o, h, l, c)]
            for x in aberto:
                d = dt.date.fromisoformat(x["dia"]); ini = dt.datetime.combine(d - dt.timedelta(days=3 if d.weekday() == 0 else 1), dt.time(18), NY); fim = dt.datetime.combine(d, dt.time(17), NY)
                v = [b for b in bars if ini <= b[0] < fim]
                if len(v) < 18: continue
                o = v[0][1]; c = v[-1][4]; cl = [b[4] for b in v]; perc = abs(cl[0] - o) + sum(abs(cl[i] - cl[i - 1]) for i in range(1, len(cl)))
                x["fim"] = {"abertura": rnd(o, 1), "fechamento": rnd(c, 1), "maxima": rnd(max(b[2] for b in v), 1), "minima": rnd(min(b[3] for b in v), 1),
                            "eficiencia": rnd(abs(c - o) / perc, 3) if perc else None, "cruzou_abertura": sum(1 for i in range(1, len(cl)) if (cl[i] - o) * (cl[i - 1] - o) < 0),
                            "retorno_pct": rnd((c / o - 1) * 100, 3)}
                try:   # janelas (NY) para os testes: 1ª hora, até 13h, últimos 30 min do pregão do ouro (13h–13h30, vencimento CME) e do GLD (15h30–16h)
                    if "q5" not in dir():
                        q5 = json.loads(get("https://query2.finance.yahoo.com/v8/finance/chart/GC%3DF?range=10d&interval=5m"))["chart"]["result"][0]
                        p5 = [(dt.datetime.fromtimestamp(t, NY), v * fz) for t, v in zip(q5["timestamp"], q5["indicators"]["quote"][0]["close"]) if v is not None]
                    em = lambda hh, mm: (lambda w: rnd(w[-1][1], 1) if w and (dt.datetime.combine(d, dt.time(hh, mm), NY) - w[-1][0]).total_seconds() <= 900 else None)([b for b in p5 if b[0] <= dt.datetime.combine(d, dt.time(hh, mm), NY) and b[0] >= ini])
                    pts = {"p0930": em(9, 30), "p1030": em(10, 30), "p1300": em(13, 0), "p1330": em(13, 30), "p1530": em(15, 30), "p1600": em(16, 0)}
                    x["fim"]["pontos"] = pts | {"fonte": "GC 5 min × fator Vantage"}
                except Exception: pass
        save("mi_diario_ouro.json", sorted(di.values(), key=lambda x: x["dia"])[-1000:])
    except Exception as e: STATUS.append({"bloco": "Diário do ouro", "ok": False, "msg": str(e)[:150]})
b_0dte()

@bloco("0DTE dólar/iene (CME)")
def b_0dte_iene():
    # opções de iene da CME (PDF do boletim) que vencem hoje (ou no próximo vencimento), convertidas para USDJPY:
    # strike K (JPY/USD) → 1/K; call de iene = put de USDJPY e vice-versa. Vencimento das opções de câmbio: 9h de Chicago (10h NY).
    cad = [o for o in ler("iene_cadeia.json") if o.get("settle") not in (None, "")]
    if not cad: return
    NY = ZoneInfo("America/New_York"); ny = NOW.astimezone(NY)
    lim = ny.date() if ny.hour < 10 else ny.date() + dt.timedelta(days=1)
    vs = sorted({o["venc"] for o in cad if o["venc"] >= lim.isoformat()})
    if not vs: return
    def bom(v):   # série com contratos suficientes: ≥ 10 strikes e par call/put perto do futuro
        lv = [o for o in cad if o["venc"] == v]; kz = {float(o["strike"]) for o in lv}
        cpz = {float(o["strike"]) for o in lv if str(o["tipo"]).startswith("C")} & {float(o["strike"]) for o in lv if str(o["tipo"]).startswith("P")}
        F_ = float(lv[0]["futuro"]); return len(kz) >= 10 and any(abs(k / F_ - 1) < 0.006 for k in cpz)
    venc = next((v for v in vs if bom(v)), vs[0]); pulou = [v for v in vs if v < venc]; ch = [o for o in cad if o["venc"] == venc]
    F = float(ch[0]["futuro"]); pg = dt.date.fromisoformat(ch[0]["data_pregao"])
    c = closes(P["USDJPY"]); spot = c[max(c)]
    # futuro → à vista: USDJPY no horário do ajuste da CME (14h de Chicago = 15h NY) ÷ (1/F). Antes usava o fechamento diário do Yahoo,
    # que é de outro horário (corrigido 16/11/2026).
    ref = None
    try:
        q = json.loads(get("https://query2.finance.yahoo.com/v8/finance/chart/JPY%3DX?range=10d&interval=5m"))["chart"]["result"][0]
        alvo = dt.datetime.combine(pg, dt.time(15, 0), NY).timestamp()
        px = [(t, v) for t, v in zip(q["timestamp"], q["indicators"]["quote"][0]["close"]) if v is not None and t <= alvo]
        if px and alvo - px[-1][0] < 3600: ref = px[-1][1]
    except Exception as e: STATUS.append({"bloco": "0DTE iene régua", "ok": False, "msg": str(e)[:120]})
    ref = ref or c.get(pg) or spot; base = ref / (1 / F)
    cv = lambda k: rnd(k * base, 3) if k is not None else None
    uc, up, setl = {}, {}, {}   # em USDJPY: calls = puts de iene; puts = calls de iene
    for o in ch:
        ku = 1 / float(o["strike"]); jc = str(o["tipo"]).startswith("C")
        (up if jc else uc)[ku] = (up if jc else uc).get(ku, 0) + (o.get("oi") or 0); setl[(float(o["strike"]), "C" if jc else "P")] = float(o["settle"])
    ks = sorted(set(uc) | set(up)); su = spot / base   # preço à vista na escala do futuro
    perto = lambda m, f: max((k for k in m if f(k) and m[k] > 0 and abs(k / su - 1) <= 0.03), key=lambda k: m[k], default=None)
    dor = {k: sum(max(0, k - x) * n for x, n in uc.items()) + sum(max(0, x - k) * n for x, n in up.items()) for k in ks}
    kj = sorted({k for k, _ in setl}); atm = min((k for k in kj if (k, "C") in setl and (k, "P") in setl), key=lambda k: abs(k - F), default=None)
    pct = (setl[(atm, "C")] + setl[(atm, "P")]) / F if atm else None
    faixa_ok = pct is not None and 0.0005 <= pct <= 0.05
    fimv = dt.datetime.combine(dt.date.fromisoformat(venc), dt.time(10), NY)
    T0 = max((fimv - dt.datetime.combine(pg, dt.time(15), NY)).total_seconds(), 3600) / (365 * 86400)
    Nn = st.NormalDist()
    def b76(K, cp, prem):
        lo, hi = 0.005, 2.0
        for _ in range(50):
            sg = (lo + hi) / 2; d1 = (math.log(F / K) + sg * sg * T0 / 2) / (sg * math.sqrt(T0)); d2 = d1 - sg * math.sqrt(T0)
            pr = F * Nn.cdf(d1) - K * Nn.cdf(d2) if cp == "C" else K * Nn.cdf(-d2) - F * Nn.cdf(-d1)
            lo, hi = (sg, hi) if pr < prem else (lo, sg)
        return sg
    opc = []
    for o in ch:
        k = float(o["strike"]); cp = "C" if str(o["tipo"]).startswith("C") else "P"
        if (o.get("oi") or 0) > 0 and setl[(k, cp)] > 0: opc.append((k, cp, o["oi"], b76(k, cp, setl[(k, cp)])))
    Tn = max((fimv - ny).total_seconds(), 1800) / (365 * 86400)
    def gx(x):   # x em JPY/USD; sinal na ótica do USDJPY: call de USDJPY (= put de iene) +, put de USDJPY (= call de iene) −
        tot = 0
        for k, cp, n, iv in opc:
            d1 = (math.log(x / k) + iv * iv / 2 * Tn) / (iv * math.sqrt(Tn)); tot += (-1 if cp == "C" else 1) * math.exp(-d1 * d1 / 2) / (x * iv * math.sqrt(Tn)) * n
        return tot
    xs = 1 / su; gr = [xs * (1 + i / 1000) for i in range(-30, 31)]; gv = [gx(x) for x in gr]; flip = None
    for i in range(1, len(gr)):
        if (gv[i - 1] < 0) != (gv[i] < 0): flip = gr[i] if flip is None or abs(gr[i] - xs) < abs(flip - xs) else flip
    row = {"vencimento": venc, "pulou": pulou, "pregao": pg.isoformat(), "preco": rnd(spot, 3), "futuro_usdjpy": rnd(1 / F, 3), "base": rnd(base, 5),
           "abertos": int(sum(uc.values()) + sum(up.values())), "n_strikes": len(ks),
           "call_wall": cv(perto(uc, lambda k: k >= su)), "put_wall": cv(perto(up, lambda k: k <= su)),
           "max_pain": cv(min(dor, key=dor.get)) if dor else None, "gamma_flip": cv(1 / flip) if flip else None,
           "faixa_pct": rnd(pct * 100, 2) if faixa_ok else None,
           "faixa": [rnd(spot * (1 - pct), 3), rnd(spot * (1 + pct), 3)] if faixa_ok else None,
           "s1": [rnd(spot * (1 - 1.25 * pct), 3), rnd(spot * (1 + 1.25 * pct), 3)] if faixa_ok else None,
           "regime": ("gamma positivo (mercado tende a segurar/voltar)" if gx(xs) > 0 else "gamma negativo (movimentos tendem a acelerar)") if opc else None,
           "perfil": [[cv(k), int(uc.get(k, 0)), int(up.get(k, 0))] for k in ks if abs(k / su - 1) <= 0.02 and (uc.get(k, 0) or up.get(k, 0))]}
    save("mi_0dte_iene.json", [row])
    hist = {h["vencimento"]: h for h in ler("mi_0dte_iene_hist.json")}
    h = hist.get(venc) or ({k: row[k] for k in ("vencimento", "faixa", "faixa_pct", "call_wall", "put_wall", "gamma_flip", "max_pain")} if faixa_ok else None)
    if h: h["ultimo_preco"] = row["preco"]; hist[venc] = h
    save("mi_0dte_iene_hist.json", sorted(hist.values(), key=lambda x: x["vencimento"])[-500:])
b_0dte_iene()

def paredes_gld(r, p, hora, hoje):
    """GLD como COMPLEMENTO das paredes da CME (27/11 11h28): mesma regra (1σ semanal em torno do ajuste, call acima, put abaixo), foto única
    do dia com o pregão aberto, strike convertido pela razão do mesmo instante, tamanho em equivalente de contrato CME. Não soma nas barras
    da CME nem move os níveis dela. Parede a até US$ 6 da CME = "coincide com o GLD" (coincidência não é teste)."""
    f = (ler("mi_gld_oi.json") or [None])[0]
    if not f: return {"sem_dado": "ainda sem coleta com o pregão do GLD aberto"}
    d0 = dt.date.fromisoformat(f["dia"])
    uteis = sum((d0 + dt.timedelta(days=i)).weekday() < 5 for i in range(1, (hoje - d0).days + 1))
    if uteis > 1: return {"sem_dado": f"última coleta válida é de {d0:%d/%m}"}
    aj, sd = r["ajuste_nivel"], r["sd_sem"]; rz = f["r"]
    niv = [(rnd(k * rz, 1), int(round(c_ / rz)), int(round(p_ / rz)), k, c_, p_) for k, c_, p_ in f["linhas"]]
    cc = sorted(({"nivel": n, "oi": ce, "strike_gld": k, "contratos_gld": c_} for n, ce, pe, k, c_, p_ in niv if c_ > 0 and aj < n <= aj * (1 + sd)), key=lambda x: -x["contratos_gld"])
    pp = sorted(({"nivel": n, "oi": pe, "strike_gld": k, "contratos_gld": p_} for n, ce, pe, k, c_, p_ in niv if p_ > 0 and aj * (1 - sd) <= n < aj), key=lambda x: -x["contratos_gld"])
    ant = r.get("gld") or {}; chave = f"{f['dia']}|{f['hora_ny']}|{r['chave']}"
    g = {"chave": chave, "dia": f["dia"], "hora": f["hora"], "fonte": f["fonte"], "ate": f["ate"], "r": rz, "call": cc[0] if cc else None, "put": pp[0] if pp else None,
         "call2": None, "put2": None, "rompida_call": None, "rompida_put": None}
    if ant.get("chave") == chave: g.update({k: ant.get(k) for k in ("call2", "put2", "rompida_call", "rompida_put")})
    for lado, passou, cand in (("call", lambda n: p > n, cc), ("put", lambda n: p < n, pp)):
        w = g[lado]
        if not w: continue
        if not g["rompida_" + lado] and passou(w["nivel"]): g["rompida_" + lado] = {"hora": hora, "preco": p}
        if g["rompida_" + lado] and (g[lado + "2"] is None or passou(g[lado + "2"]["nivel"])):
            g[lado + "2"] = next((x for x in cand if x["strike_gld"] != w["strike_gld"] and not passou(x["nivel"])), None)
    g["coincide"] = {c_: g[x]["nivel"] for lado in ("call", "put") for c_ in (lado, lado + "2") for x in (lado, lado + "2")
                     if r.get(c_) and g.get(x) and abs(g[x]["nivel"] - r[c_]["nivel"]) <= 6}
    g["barras"] = [[n, ce, pe] for n, ce, pe, *_ in sorted(niv) if abs(n / aj - 1) <= max(sd * 1.15, 0.025) and (ce or pe)]
    return g

@bloco("Paredes das opções (CME)")
def b_paredes():
    """CALL WALL e PUT WALL (27/11/2026, decisão do dono; claude/quant-opcoes-fica-sai.md). Referência, SEM TESTE.
    Fixas na chegada do boletim: somam o contrato em aberto dos vencimentos coletados ainda vivos na data do boletim; só strikes a até
    1σ semanal do ajuste; call = mais calls ACIMA do ajuste, put = mais puts ABAIXO. Não andam com o preço. Preço passou = "rompida" e
    mostra a 2ª parede (maior em aberto além do preço, dentro do mesmo limite). Gravadas todo dia em mi_paredes_hist.json para o teste."""
    NY = ZoneInfo("America/New_York"); ny = NOW.astimezone(NY)
    ant = {x["ativo"]: x for x in ler("mi_paredes.json")}; saida = []
    hist = {(h["dia"], h["ativo"]): h for h in ler("mi_paredes_hist.json")}
    dia_s = (ny + dt.timedelta(hours=6)).date()
    for ativo, arq in (("XAUUSD", "ouro_cadeia.json"), ("USDJPY", "iene_cadeia.json")):
        try:
            cad = [o for o in ler(arq) if o.get("settle") not in (None, "") and len(str(o.get("venc"))) == 10]
            if not cad: continue
            pg = cad[0]["data_pregao"]
            mens = [o for o in ler("ouro_mensal.json") if o.get("data_pregao") == pg] if ativo == "XAUUSD" else []   # mensal somado (27/11 11h28)
            cad = cad + mens; bol = (ler(arq.replace("cadeia", "boletim")) or [{}])[0]
            vivos = sorted({o["venc"] for o in cad if o["venc"] > pg})
            F = float(next(o["futuro"] for o in cad if o["venc"] == vivos[0]))
            vivos = [v for v in vivos if abs(float(next(o["futuro"] for o in cad if o["venc"] == v)) / F - 1) < 0.004]   # só o mesmo contrato futuro
            chave = f"{pg}|{bol.get('situacao')}" + (f"|{REGUA['medido']}|{REGUA['base']}|mensal{len(mens)}" if ativo == "XAUUSD" else "")
            fr = next((r for r in ler("mi_faixa.json") if r["ativo"] == ativo), None)
            if not fr: raise ValueError("sem a faixa da volatilidade")
            r = ant.get(ativo)
            if not r or r.get("chave") != chave:   # boletim novo: fixa
                sd = (fr.get("mapa") or {}).get("sd_sem") or fr["iv"] / 100 * math.sqrt(5 / 252)
                oi = {"C": {}, "P": {}}
                for o in cad:
                    if o["venc"] in vivos and (o.get("oi") or 0) > 0:
                        t = str(o["tipo"])[0]; k = float(o["strike"]); oi[t][k] = oi[t].get(k, 0) + o["oi"]
                alvo = dt.datetime.combine(dt.date.fromisoformat(pg), dt.time(13 if ativo == "XAUUSD" else 15, 30 if ativo == "XAUUSD" else 0), NY).timestamp()
                sym = REGUA["contrato"] + ".CMX" if ativo == "XAUUSD" else "JPY=X"
                q = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=10d&interval=5m"))["chart"]["result"][0]
                px = [(t, v) for t, v in zip(q["timestamp"], q["indicators"]["quote"][0]["close"]) if v is not None and t <= alvo - (300 if ativo == "XAUUSD" else 0)]
                if not px or alvo - px[-1][0] > 3600: raise ValueError(f"sem o preço de {sym} no horário do ajuste de {pg}")
                ref = px[-1][1]
                if ativo == "XAUUSD":
                    if abs(ref / F - 1) >= 0.004: raise ValueError(f"opções do boletim são de outro contrato que não {REGUA['contrato']} ({F} × {round(ref, 1)}): remedir a régua")
                    desc = base_vantage(dt.date.fromisoformat(vivos[0])); nivel = lambda k: rnd(k - desc, 1)
                    # no ouro e no iene os grupos abaixo já saem na ótica do ATIVO: "C" = parede de cima, "P" = parede de baixo
                    cima = {k: n for k, n in oi["C"].items() if F < k <= F * (1 + sd)}
                    baixo = {k: n for k, n in oi["P"].items() if F * (1 - sd) <= k < F}
                else:   # call de USDJPY = put de iene (strike abaixo do ajuste em JPY/USD) e vice-versa; nível = 1/K na régua do à vista
                    desc = None; base = ref * F; nivel = lambda k: rnd(base / k, 3)
                    cima = {k: n for k, n in oi["P"].items() if F * (1 - sd) <= k < F}
                    baixo = {k: n for k, n in oi["C"].items() if F < k <= F * (1 + sd)}
                lista = lambda m: sorted(({"strike": k, "oi": int(n), "nivel": nivel(k)} for k, n in m.items()), key=lambda x: -x["oi"])
                cc, pp = lista(cima), lista(baixo)
                r = {"ativo": ativo, "chave": chave, "pregao": pg, "situacao": bol.get("situacao"), "vencimentos": vivos, "ajuste": F,
                     "desconto": desc, "ajuste_nivel": rnd(F - desc, 1) if desc is not None else rnd(ref, 3), "sd_sem": rnd(sd, 6),
                     "fixado_em": NOW.strftime("%d/%m %H:%M"), "candidatas_call": cc, "candidatas_put": pp, "call": cc[0] if cc else None,
                     "put": pp[0] if pp else None, "call2": None, "put2": None, "rompida_call": None, "rompida_put": None, "rotulo": "referência, sem teste",
                     "com_mensal": bool(mens), "mudancas": []}
                a_ = ant.get(ativo)
                if a_ and a_.get("pregao") == pg and a_.get("call") is not None:   # refixou no mesmo boletim: registra o que mudou
                    r["mudancas"] = (a_.get("mudancas") or []) + [{"hora": NOW.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M"),
                        "antes": {l: a_.get(l) for l in ("call", "put", "call2", "put2")}, "vencimentos_antes": a_.get("vencimentos")}]
                    for l in ("call", "put"):
                        if r[l] and a_.get(l) and a_[l]["nivel"] == r[l]["nivel"]: r["rompida_" + l] = a_.get("rompida_" + l)
            # GRANDES FORA DA FAIXA (27/11 12:22): strikes entre 1σ e 2σ semanal do ajuste com MAIS contratos que a parede do mesmo lado.
            # Só aparecem no mapa, na tabela e no texto; não mudam as paredes nem a regra delas.
            A, sd_ = r["ajuste"], r["sd_sem"]; fora = {"call": [], "put": []}
            for lado in ("call", "put"):
                w = r.get(lado)
                if not w: continue
                acima = (lado == "call") == (ativo == "XAUUSD"); soma = {}
                for o in cad:
                    k = float(o["strike"])
                    if o["venc"] in r["vencimentos"] and str(o["tipo"])[0] == ("C" if acima else "P") and (o.get("oi") or 0) > 0 \
                            and (A * (1 + sd_) < k <= A * (1 + 2 * sd_) if acima else A * (1 - 2 * sd_) <= k < A * (1 - sd_)):
                        soma[k] = soma.get(k, 0) + o["oi"]
                nv = (lambda k: rnd(k - r["desconto"], 1)) if ativo == "XAUUSD" else (lambda k: rnd(r["ajuste_nivel"] * A / k, 3))
                fora[lado] = sorted(({"strike": k, "oi": int(n), "nivel": nv(k)} for k, n in soma.items() if n > w["oi"]), key=lambda x: x["nivel"])
            r["fora_call"], r["fora_put"] = fora["call"], fora["put"]
            # barras do mapa (mesma soma das paredes): [nível, calls, puts] na ótica do ativo, até 1σ da semana com folga, ou até o maior
            # strike fora da faixa daquele lado; nunca além de 2σ
            bar = {}; ac_ = lambda lado: (lado == "call") == (ativo == "XAUUSD")
            janela = {ac_(l): min(max([max(sd_ * 1.15, 0.025)] + [abs(x["strike"] / A - 1) for x in fora[l]]), 2 * sd_) for l in ("call", "put")}
            for o in cad:
                k = float(o["strike"])
                if o["venc"] in r["vencimentos"] and (o.get("oi") or 0) > 0 and abs(k / A - 1) <= janela[k > A] + 1e-9:
                    nv = rnd(k - r["desconto"], 1) if ativo == "XAUUSD" else rnd(r["ajuste_nivel"] * r["ajuste"] / k, 3)
                    cima_ = str(o["tipo"])[0] == ("C" if ativo == "XAUUSD" else "P")
                    bar.setdefault(nv, [0, 0])[0 if cima_ else 1] += int(o["oi"])
            r["barras"] = [[n, c_, p_] for n, (c_, p_) in sorted(bar.items())]
            p = fr["preco"]; hora = NOW.strftime("%d/%m %H:%M")
            z_ = (ler("mi_0dte.json") or [{}])[0]
            r["preco_hora"] = z_.get("preco_hora") if ativo == "XAUUSD" and z_.get("ouro") == p else hora
            for lado, passou in (("call", lambda n: p > n), ("put", lambda n: p < n)):
                w = r.get(lado)
                if not w: continue
                if not r.get("rompida_" + lado) and passou(w["nivel"]): r["rompida_" + lado] = {"hora": hora, "preco": p}
                if r.get("rompida_" + lado):
                    w2 = r.get(lado + "2")
                    if w2 is None or passou(w2["nivel"]):   # a 2ª só troca quando o preço passa dela (não anda para trás)
                        r[lado + "2"] = next((x for x in r["candidatas_" + lado] if x["strike"] != w["strike"] and not passou(x["nivel"])), None)
            r["preco"] = p; r.pop("sem_dado", None)
            if ativo == "XAUUSD": r["gld"] = paredes_gld(r, p, hora, ny.date())
            saida.append(r)
            if dia_s.weekday() < 5:
                h = hist.get((dia_s.isoformat(), ativo)) or {"dia": dia_s.isoformat(), "ativo": ativo, "max_visto": p, "min_visto": p}
                h.update({k: r[k] for k in ("pregao", "ajuste", "desconto", "sd_sem", "call", "put", "call2", "put2", "rompida_call", "rompida_put")})
                h.update({"vencimentos": r["vencimentos"], "mudancas": r.get("mudancas"), "fora_call": r["fora_call"], "fora_put": r["fora_put"]})
                if r.get("gld"): h["gld"] = {k: v for k, v in r["gld"].items() if k != "barras"}
                h.update({"max_visto": max(h["max_visto"], p), "min_visto": min(h["min_visto"], p), "ultimo": p, "atualizado": hora})
                hist[(dia_s.isoformat(), ativo)] = h
        except Exception as e:
            STATUS.append({"bloco": "Paredes das opções " + ativo, "ok": False, "msg": str(e)[:200]})
            r = ant.get(ativo); atual = str((ler(arq.replace("cadeia", "boletim")) or [{}])[0].get("data_pregao"))
            # nunca mostra parede de boletim antigo como se fosse a atual
            saida.append(r if r and r.get("pregao") == atual else {"ativo": ativo, "sem_dado": str(e)[:200], "rotulo": "referência, sem teste"})
    save("mi_paredes.json", saida)
    save("mi_paredes_hist.json", sorted(hist.values(), key=lambda h: (h["dia"], h["ativo"]))[-2000:])
b_paredes()

@bloco("Placar: onde o preço segurou")
def b_placar():
    """30/11/2026: registra os maiores níveis antes do preço chegar, confere com barras de 5 min e compara com níveis sorteados."""
    w = next((x for x in ler("mi_paredes.json") if x.get("ativo") == "XAUUSD"), None)
    q = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{REGUA['contrato']}.CMX?range=5d&interval=5m"))["chart"]["result"][0]
    i = q["indicators"]["quote"][0]; barras = []
    for t, a, h, l, c in zip(q.get("timestamp") or [], i["open"], i["high"], i["low"], i["close"]):
        if None in (a, h, l, c): continue
        b_ = base_vantage(dt.datetime.fromtimestamp(t, BRT).date()); barras.append((t, a - b_, h - b_, l - b_, c - b_))
    if not barras: raise ValueError("sem barras de 5 min do ouro")
    # gamma flips do dia (30/11, pedido do dono): CME = ajuste anterior; GLD só depois de fixado (10h de NY). Em teste, não é sinal.
    d_ = placar.sessao(NOW)[0].isoformat(); z = next(iter(ler("mi_0dte.json")), {}); flips = {}
    if z.get("vencimento") == d_:
        flips["cme"] = (z.get("cme") or {}).get("gamma_flip")
        if z.get("gld_ok") and str(z.get("fixacao", "")).startswith("fixo"): flips["gld"] = z.get("gamma_flip")
    if w: w = dict(w, flips=flips)
    regs = placar.atualiza(ler("mi_placar.json"), w, barras, NOW)[-40000:]
    save("mi_placar.json", regs); save("mi_placar_resumo.json", placar.resumo(regs, NOW))
    # CONE DO DIA (30/11, pedido do dono): quanto andou e se ficou dentro, dia a dia
    pad = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "data", "padrao.json"), encoding="utf-8"))
    cr = cone.atualiza(ler("mi_cone.json"), ler("mi_faixa_ouro.json"), barras, pad["hora_ouro_sigma_dia"], NOW)
    save("mi_cone.json", cr); save("mi_cone_resumo.json", cone.resumo(cr))
b_placar()

@bloco("Toques nas paredes")
def b_toques():
    """30/11/2026: grava cada toque nos níveis do placar com os itens do checklist de Estratégias. Só gravação."""
    reg = ler("mi_placar.json")
    if not reg: return
    def velas(sym, faixa, passo, seg, desconta=True):
        q = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{sym}?range={faixa}&interval={passo}", timeout=15))["chart"]["result"][0]
        i = q["indicators"]["quote"][0]; out = []
        for t, a, h, l, c, v in zip(q.get("timestamp") or [], i["open"], i["high"], i["low"], i["close"], i["volume"]):
            if None in (a, h, l, c) or t + seg > NOW.timestamp(): continue   # só vela fechada
            b_ = base_vantage(dt.datetime.fromtimestamp(t, BRT).date()) if desconta else 0
            out.append((t, a - b_, h - b_, l - b_, c - b_, v or 0))
        return out
    m5 = velas(REGUA["contrato"] + ".CMX", "5d", "5m", 300)
    if not m5: raise ValueError("sem barras de 5 min do ouro")
    h1, dxy = [], []
    try: h1 = velas(REGUA["contrato"] + ".CMX", "60d", "1h", 3600)
    except Exception as e: print("toques: sem 1 h", e)
    try: dxy = [(b[0], b[4]) for b in velas("DX-Y.NYB", "5d", "5m", 300, False)]
    except Exception as e: print("toques: sem DXY", e)
    save("mi_toques.json", toques.atualiza(ler("mi_toques.json"), reg, m5, h1, dxy, NOW)[-30000:])
b_toques()

def regua_dias(csv_txt, gc):
    """Casa o XAUUSD do MT5 (candles de 1 min em UTC) com o futuro no MESMO minuto. Devolve {pregão: resumo}.
    gc = resposta do Yahoo (chart 1m). Ficam de fora a barra do futuro ainda em formação e as sem negócio (preço atrasado)."""
    mt5 = {}
    for l in csv_txt.splitlines():
        c = l.split(",")
        if len(c) == 5 and c[0].isdigit(): mt5[int(c[0]) // 60] = float(c[4])
    q = gc["indicators"]["quote"][0]
    barras = {t // 60: p for t, p, v in zip(gc.get("timestamp") or [], q.get("close") or [], q.get("volume") or []) if p is not None and v}
    if barras: barras.pop(max(barras))
    por = {}
    for m in sorted(set(mt5) & set(barras)):
        dia = (dt.datetime.fromtimestamp(m * 60, ZoneInfo("America/New_York")) + dt.timedelta(hours=6)).date()
        if dia.weekday() < 5: por.setdefault(dia, []).append((m * 60, barras[m] - mt5[m]))
    saida = {}
    for dia, v in por.items():
        med = st.median([x for _, x in v]); atual = base_vantage(dia)
        saida[dia.isoformat()] = {"dia": dia.isoformat(), "n": len(v), "mediana": rnd(med, 2), "desvio": rnd(st.median([abs(x - med) for _, x in v]), 2),
                                  "de": v[0][0], "ate": v[-1][0], "regua_datada": atual, "mediana_menos_regua": rnd(med - atual, 2)}
    return saida

def regua_travas(dias):
    """Dia vale com 60 minutos casados ou mais, dispersão até US$ 1 (acima disso o horário ou o contrato não batem)
    e mudança de até US$ 3 sobre o último dia válido."""
    ant = None
    for k in sorted(dias):
        d = dias[k]
        d["travada"] = ant is not None and abs(d["mediana"] - ant) > 3
        d["valido"] = d["n"] >= 60 and d["desvio"] <= 1.0 and not d["travada"]
        if d["valido"]: ant = d["mediana"]
    return [dias[k] for k in sorted(dias)]

@bloco("Régua pelo MT5 (só gravando)")
def b_regua_mt5():
    """27/11/2026 (aprovado pelo dono): futuro menos XAUUSD da Vantage no mesmo minuto, mediana do pregão.
    SÓ GRAVA em mi_regua_mt5.json; o painel segue com a REGUA datada até 3 pregões válidos e nova decisão."""
    try: txt = get(URL_REGUA_MT5, timeout=10)
    except urllib.error.HTTPError as e:
        if e.code != 404: raise
        STATUS.append({"bloco": "Régua pelo MT5 (só gravando)", "ok": True, "msg": "aguardando o primeiro envio do MT5"}); return
    if isinstance(txt, bytes): txt = txt.decode()
    gc = json.loads(get(f"https://query2.finance.yahoo.com/v8/finance/chart/{REGUA['contrato']}.CMX?range=5d&interval=1m", timeout=15))["chart"]["result"][0]
    dias = {d["dia"]: d for d in ler("mi_regua_mt5.json")}
    for k, d in regua_dias(txt, gc).items():
        if d["n"] >= dias.get(k, {}).get("n", 0): dias[k] = d   # o envio cobre 24 h: fica a leitura mais completa do pregão
    saida = regua_travas(dias)[-60:]
    save("mi_regua_mt5.json", saida)
    hoje = (NOW.astimezone(ZoneInfo("America/New_York")) + dt.timedelta(hours=6)).date().isoformat()
    ok = sum(1 for d in saida if d["valido"] and d["dia"] < hoje)
    u = saida[-1] if saida else {}
    STATUS.append({"bloco": "Régua pelo MT5 (só gravando)", "ok": True, "msg": f"{ok} pregões válidos completos (mínimo 3); {u.get('dia')}: {u.get('n', 0)} minutos, mediana {u.get('mediana')}, régua datada {u.get('regua_datada')}"})
b_regua_mt5()

@bloco("Backtest diário")
def b_valid():
    # confere o que o painel projetou contra o que aconteceu: toque dos níveis do mapa, faixa das opções e 0DTE
    tb = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "data", "toque_tabela.json")))
    hoje = NOW.astimezone(ZoneInfo("America/New_York")); hs = (hoje + dt.timedelta(hours=6)).date(); seg = hs - dt.timedelta(days=hs.weekday())
    mh = ler("mi_mapa_hist.json"); out = {"atualizado": NOW.strftime("%d/%m %H:%M"), "mapa": [], "faixa": [], "zdte": None}
    for a in [x for x in tb if not x.startswith("_")]:
        for tp in ("dia", "sem"):
            fe = [h for h in mh if h["ativo"] == a and h["tipo"] == tp and h["sd"] and dt.date.fromisoformat(h["ini"]) < (hs if tp == "dia" else seg)]
            if not fe: continue
            nv = []
            for x in (0.5, 1, 1.5, 2):
                i = tb[a]["k"].index(x)
                nv.append({"k": x, "prev_cima": tb[a][tp + "_toca_cima"][i], "prev_baixo": tb[a][tp + "_toca_baixo"][i],
                           "real_cima": rnd(100 * sum(h["max"] >= h["ab"] * math.exp(x * h["sd"]) for h in fe) / len(fe), 0),
                           "real_baixo": rnd(100 * sum(h["min"] <= h["ab"] * math.exp(-x * h["sd"]) for h in fe) / len(fe), 0)})
            out["mapa"].append({"ativo": a, "tipo": tp, "n": len(fe), "desde": min(h["ini"] for h in fe), "niveis": nv})
    fh = ler("mi_faixa_hist.json")
    for a in sorted({h["ativo"] for h in fh}):
        h = sorted((x for x in fh if x["ativo"] == a and x.get("iv") and dt.date.fromisoformat(x["data"]).weekday() < 5), key=lambda x: x["data"]); d1 = d2 = n = 0   # sem sábado e domingo
        for p, q in zip(h, h[1:]):
            if (dt.date.fromisoformat(q["data"]) - dt.date.fromisoformat(p["data"])).days > 4: continue
            z = abs(math.log(q["preco"] / p["preco"])) / (p["iv"] / 100 / math.sqrt(252)); n += 1; d1 += z <= 1; d2 += z <= 2
        if n: out["faixa"].append({"ativo": a, "n": n, "dentro_1s": rnd(100 * d1 / n, 0), "dentro_2s": rnd(100 * d2 / n, 0), "teorico": [68, 95]})
    zh = [z for z in ler("mi_0dte_hist.json") if z["vencimento"] < hoje.date().isoformat() and z.get("ultimo_ouro") and z.get("faixa")]
    if zh:
        dentro = sum(z["faixa"][0] <= z["ultimo_ouro"] <= z["faixa"][1] for z in zh)
        par = [z for z in zh if z.get("put_wall") and z.get("call_wall")]
        zc = [z for z in zh if (z.get("cme") or {}).get("faixa")]
        if zc:   # mesma conferência com a faixa e as paredes da CME
            pc = [z for z in zc if z["cme"].get("put_wall") and z["cme"].get("call_wall")]
            out["zdte_cme"] = {"n": len(zc), "dentro_faixa": rnd(100 * sum(z["cme"]["faixa"][0] <= z["ultimo_ouro"] <= z["cme"]["faixa"][1] for z in zc) / len(zc), 0),
                               "entre_paredes": rnd(100 * sum(z["cme"]["put_wall"] <= z["ultimo_ouro"] <= z["cme"]["call_wall"] for z in pc) / len(pc), 0) if pc else None}
        out["zdte"] = {"n": len(zh), "dentro_faixa": rnd(100 * dentro / len(zh), 0),
                       "entre_paredes": rnd(100 * sum(z["put_wall"] <= z["ultimo_ouro"] <= z["call_wall"] for z in par) / len(par), 0) if par else None}
    save("mi_validacao.json", [out])
b_valid()

# ---------------------------------------------------------------- Fear & Greed (CNN)
@bloco("Fear & Greed (CNN)")
def b_fg():
    j = json.loads(get("https://production.dataviz.cnn.io/index/fearandgreed/graphdata", {"Referer": "https://edition.cnn.com/", "Origin": "https://edition.cnn.com"}))
    f = j["fear_and_greed"]
    FG.update({"fg": rnd(f["score"], 0), "fg_txt": f.get("rating"), "fg_ontem": rnd(f.get("previous_close"), 0),
               "fg_semana": rnd(f.get("previous_1_week"), 0), "fg_mes": rnd(f.get("previous_1_month"), 0), "fg_ano": rnd(f.get("previous_1_year"), 0)})
FG = {}
b_fg()

# ---------------------------------------------------------------- agenda red folder
@bloco("Agenda econômica (Forex Factory)")
def b_agenda():
    rows = []
    urls = {}
    try:
        for ev in ET.fromstring(get("https://nfs.faireconomy.media/ff_calendar_thisweek.xml")).iter("event"):
            urls[(ev.findtext("title"), ev.findtext("country"), ev.findtext("date"))] = (ev.findtext("url") or "").strip()
    except Exception: pass
    for u in ("https://nfs.faireconomy.media/ff_calendar_thisweek.json",):
        for e in json.loads(get(u)):
            d0 = dt.datetime.fromisoformat(e["date"]); e["url"] = urls.get((e.get("title"), e.get("country"), d0.strftime("%m-%d-%Y")), "")
            if e.get("country") not in ("USD", "EUR", "GBP", "JPY", "CHF") or e.get("impact") not in ("High", "Medium"): continue
            t = dt.datetime.fromisoformat(e["date"]).astimezone(BRT)
            rows.append({"quando": t.strftime("%Y-%m-%d %H:%M"), "data": t.date().isoformat(), "hora": t.strftime("%H:%M"), "moeda": e["country"],
                         "evento": e["title"], "impacto": "Alto" if e["impact"] == "High" else "Médio",
                         "previsao": e.get("forecast") or "", "anterior": e.get("previous") or "", "url": e.get("url") or ""})
    rows.sort(key=lambda r: r["quando"])
    save("mi_agenda.json", rows)
b_agenda()

# ---------------------------------------------------------------- "Atual" oficial dos EUA (reserva do biquote)
# BLS (payroll, desemprego, salário-hora, CPI, PPI) e FRED (seguro-desemprego, varejo, PCE, JOLTS, PIB).
# A API do BLS sem chave aceita 25 consultas/dia: só consulta perto de divulgações americanas.
EUA_BLS = {  # evento do Forex Factory: (série, cálculo, unidade, casas)
    "Non-Farm Employment Change": ("CES0000000001", "diff", "K", 0), "Unemployment Rate": ("LNS14000000", "lvl", "%", 1),
    "Average Hourly Earnings m/m": ("CES0500000003", "pct", "%", 1), "CPI m/m": ("CUSR0000SA0", "pct", "%", 1),
    "Core CPI m/m": ("CUSR0000SA0L1E", "pct", "%", 1), "CPI y/y": ("CUUR0000SA0", "yoy", "%", 1),
    "PPI m/m": ("WPSFD4", "pct", "%", 1), "Core PPI m/m": ("WPSFD49104", "pct", "%", 1)}
EUA_FRED = {
    "Unemployment Claims": ("ICSA", "lvl", "K", 0, 1e-3), "Retail Sales m/m": ("RSAFS", "pct", "%", 1, 1),
    "Core Retail Sales m/m": ("RSFSXMV", "pct", "%", 1, 1), "Core PCE Price Index m/m": ("PCEPILFE", "pct", "%", 1, 1),
    "JOLTS Job Openings": ("JTSJOL", "lvl", "M", 2, 1e-3), "Advance GDP q/q": ("A191RL1Q225SBEA", "lvl", "%", 1, 1)}
def _calc(serie, modo):   # serie: [(periodo, valor)] em ordem
    (p1, v1) = serie[-1]
    if modo == "lvl": return p1, v1
    if modo == "diff": return p1, v1 - serie[-2][1]
    if modo == "pct": return p1, (v1 / serie[-2][1] - 1) * 100
    if modo == "yoy": return p1, (v1 / serie[-13][1] - 1) * 100

@bloco("Atual oficial EUA (BLS/FRED)")
def b_eua():
    ant = ler("mi_eua.json")
    perto = any(r["moeda"] == "USD" and -15 <= (NOW - dt.datetime.fromisoformat(r["quando"] + ":00-03:00")).total_seconds() / 60 <= 240
                for r in ler("mi_agenda.json"))
    if ant and not perto: return   # fora da janela: mantém o arquivo anterior
    rows = {r["evento"]: r for r in ant}
    try:
        req = urllib.request.Request("https://api.bls.gov/publicAPI/v1/timeseries/data/", data=json.dumps({"seriesid": sorted({v[0] for v in EUA_BLS.values()})}).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": "painel-mercado"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_REQ) as r: js = json.loads(r.read())
        if js.get("status") != "REQUEST_SUCCEEDED": raise ValueError("; ".join(js.get("message", []))[:200])
        por = {}
        for sr in js.get("Results", {}).get("series", []):
            pts = sorted((f"{d['year']}-{d['period'][1:]}", float(d["value"])) for d in sr["data"] if d["period"].startswith("M") and d["period"] != "M13" and d["value"] not in ("-", ""))
            por[sr["seriesID"]] = pts
        for ev, (sid, modo, un, cs) in EUA_BLS.items():
            if len(por.get(sid, [])) >= 14:
                p1, v = _calc(por[sid], modo); rows[ev] = {"evento": ev, "periodo": p1, "valor": round(v, 3), "unidade": un, "casas": cs, "fonte": "BLS"}
    except Exception as e:
        STATUS.append({"bloco": "BLS", "ok": False, "msg": str(e)[:200]})
    ini = (NOW.date() - dt.timedelta(days=500)).isoformat()
    for ev, (sid, modo, un, cs, esc) in EUA_FRED.items():
        try:
            pts = sorted(fred([sid], ini)[sid].items())
            p1, v = _calc([(d.isoformat()[:7] if modo != "lvl" or un != "K" else d.isoformat(), x) for d, x in pts], modo)
            if modo == "lvl": v = v * esc
            rows[ev] = {"evento": ev, "periodo": p1, "valor": round(v, 3), "unidade": un, "casas": cs, "fonte": "FRED"}
        except Exception as e:
            STATUS.append({"bloco": "FRED: " + sid, "ok": False, "msg": str(e)[:120]})
    save("mi_eua.json", list(rows.values()))
b_eua()

def periodo_certo(evento, data, periodo):
    """O período do dado oficial é o que sai nessa data? Evita gravar o mês anterior enquanto o FRED não atualiza."""
    if not periodo: return False
    d = dt.date.fromisoformat(data)
    if evento == "Unemployment Claims": return 0 <= (d - dt.date.fromisoformat(periodo)).days <= 8
    m = d.year * 12 + d.month - 1
    m -= 2 if evento == "JOLTS Job Openings" else 1
    if evento == "Advance GDP q/q": m -= m % 3   # 1º mês do trimestre anterior
    return periodo[:7] == f"{m // 12}-{m % 12 + 1:02d}"

@bloco("Histórico de surpresas (EUA)")
def b_surpresa():
    # grava previsão, anterior e resultado de cada dado americano de alto impacto, para testar depois se dá para
    # prever o lado da surpresa (acima/abaixo da previsão). Não aparece no painel.
    h = {(r["data"], r["evento"]): r for r in ler("mi_surpresa_hist.json")}
    eua = {r["evento"]: r for r in ler("mi_eua.json")}
    for r in ler("mi_agenda.json"):
        if r["moeda"] != "USD" or r["impacto"] != "Alto": continue
        k = (r["data"], r["evento"]); x = h.setdefault(k, {"data": r["data"], "hora": r["hora"], "evento": r["evento"]})
        if r.get("previsao"): x["previsao"] = r["previsao"]
        if r.get("anterior"): x["anterior"] = r["anterior"]
        quando = dt.datetime.fromisoformat(r["quando"] + ":00-03:00")
        e = eua.get(r["evento"])
        if "atual" not in x and e and NOW >= quando + dt.timedelta(minutes=10) and periodo_certo(r["evento"], r["data"], e.get("periodo")):   # resultado oficial (BLS/FRED)
            x.update({"atual": e.get("valor"), "periodo": e.get("periodo"), "fonte": e.get("fonte"), "gravado": NOW.strftime("%Y-%m-%d %H:%M")})
    # revisa o histórico: apaga resultado de período errado e preenche se o dado certo ainda for o atual
    for x in h.values():
        ev = x["evento"]
        if ev not in EUA_BLS and ev not in EUA_FRED: continue
        if "atual" in x and not periodo_certo(ev, x["data"], x.get("periodo")):
            for k_ in ("atual", "periodo", "fonte", "gravado"): x.pop(k_, None)
        e = eua.get(ev)
        if "atual" not in x and e and x["data"] <= NOW.date().isoformat() and periodo_certo(ev, x["data"], e.get("periodo")) \
                and NOW >= dt.datetime.fromisoformat(f"{x['data']}T{x['hora']}:00-03:00") + dt.timedelta(minutes=10):
            x.update({"atual": e.get("valor"), "periodo": e.get("periodo"), "fonte": e.get("fonte"), "gravado": NOW.strftime("%Y-%m-%d %H:%M")})
    # nowcast de inflação do Fed de Cleveland (CPI/PCE): guarda o bruto 1× por dia para os eventos de inflação
    cl = ler("cleveland_nowcast.json"); hoje = NOW.date().isoformat()
    antes = json.dumps(cl)
    if not cl or cl[-1].get("data") != hoje:
        for u in ("https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_month.json",
                  "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_quarter.json"):
            try: cl.append({"data": hoje, "url": u, "bruto": json.loads(get(u))}); break
            except Exception as e: erro = (u[-25:] + " " + str(e))[:120]
        else: cl.append({"data": hoje, "erro": erro}); STATUS.append({"bloco": "Nowcast Cleveland", "ok": False, "msg": erro})   # tenta de novo só amanhã
    # cada bruto traz a série inteira desde 2013 (~7 MB): inteiro só no último; nos anteriores, os 3 meses mais novos
    # (acima de 100 MB o GitHub recusa a branch "dados" e a coleta inteira falha, como em 28/11/2026)
    cl = cl[-30:]
    cheios = [i for i, x in enumerate(cl) if x.get("bruto")]
    for i in cheios[:-1]: cl[i]["bruto"] = cl[i]["bruto"][-3:]
    if json.dumps(cl) != antes: save("cleveland_nowcast.json", cl)
    save("mi_surpresa_hist.json", sorted(h.values(), key=lambda x: (x["data"], x["hora"]))[-3000:])
b_surpresa()

# ---------------------------------------------------------------- notícias
@bloco("Notícias (RSS)")
def b_news():
    rows = []
    GN = "https://news.google.com/rss/search?q=" + urllib.parse.quote('forex OR "federal reserve" OR ECB OR "Bank of England" OR "Bank of Japan" OR "treasury yields" OR "gold price" OR nasdaq when:1d') + "&hl=en-US&gl=US&ceid=US:en"
    for fonte, u in (("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_marketpulse"), ("FT", "https://www.ft.com/markets?format=rss"), ("Google News", GN),
                     ("Fed", "https://www.federalreserve.gov/feeds/press_all.xml"), ("BCE", "https://www.ecb.europa.eu/rss/press.html")):
        try:
            root = ET.fromstring(get(u))
            for it in root.iter("item"):
                tt = (it.findtext("title") or "").strip(); ln = (it.findtext("link") or "").strip(); pd = it.findtext("pubDate") or ""
                try: when = dt.datetime.strptime(pd.strip()[:25].strip(), "%a, %d %b %Y %H:%M:%S").replace(tzinfo=dt.timezone.utc).astimezone(BRT)
                except Exception: when = None
                if when and when < NOW - dt.timedelta(days=10 if fonte in ("Fed", "BCE") else 2): continue
                fo = fonte
                if fonte == "Google News" and " - " in tt: tt, fo = tt.rsplit(" - ", 1)
                rows.append({"fonte": fo, "titulo": tt, "link": ln, "quando": when.strftime("%Y-%m-%d %H:%M") if when else ""})
        except Exception as e:
            STATUS.append({"bloco": "Notícias: " + fonte, "ok": False, "msg": str(e)[:200]})
    rows.sort(key=lambda r: r["quando"], reverse=True)
    if not rows: raise ValueError("nenhum feed respondeu")
    seen = set(); uniq = []
    for r in rows:
        k = r["titulo"].lower()[:60]
        if k not in seen: seen.add(k); uniq.append(r)
    TAGS = {"Fed": ["fed ", "federal reserve", "powell", "fomc"], "BCE": ["ecb", "lagarde", "euro zone", "eurozone"], "BoE": ["bank of england", "boe", "bailey"],
            "BoJ": ["bank of japan", "boj", "ueda", "yen"], "SNB": ["snb", "swiss"], "Ouro": ["gold"], "Nasdaq": ["nasdaq", "tech stock", "chip", "nvidia", "ai stock"],
            "Juros": ["yield", "treasur", "bond"], "Dólar": ["dollar", "dxy"], "Euro": ["euro "], "Libra": ["pound", "sterling"], "Petróleo": ["oil", "crude", "opec", "brent"],
            "Dados": ["payroll", "cpi", "inflation", "jobs", "gdp", "pmi", "jobless", "retail sales"]}
    for r in uniq:
        t = " " + r["titulo"].lower() + " "
        r["tags"] = [k for k, ws in TAGS.items() if any(w in t for w in ws)]
    save("mi_noticias.json", uniq[:80])
b_news()

# ---------------------------------------------------------------- score 0-100 por ativo (regras transparentes)
PESOS = {"Tendência": 20, "Movimento de hoje": 10, "Juros (macro)": 20, "Dólar (DXY)": 15, "COT": 15, "Risco (VIX/F&G)": 10, "Sazonalidade": 5, "Valor justo": 5}
DOLAR = {"EURUSD": -1, "GBPUSD": -1, "XAUUSD": -1, "NAS100": -1, "USDJPY": 1, "USDCHF": 1}
RISCO = {"NAS100": -1, "USDJPY": -0.7, "USDCHF": -0.5, "GBPUSD": -0.3, "EURUSD": -0.2, "XAUUSD": 0.3}
ESC = {"XAUUSD": 3, "NAS100": 4}
def clamp(x): return max(-1.0, min(1.0, x))
@bloco("Score")
def b_score():
    at = {r["ativo"]: r for r in ler("mi_ativos.json")}; cot = ler("mi_cot.json"); mac = {r["serie"]: r for r in ler("mi_macro.json")}
    vixp = (mac.get("VIX") or {}).get("pctil_1a"); fg = FG.get("fg")
    ro = []
    if vixp is not None: ro.append((vixp - 50) / 50)
    if fg is not None: ro.append((50 - fg) / 50)
    risk_off = clamp(sum(ro) / len(ro)) if ro else 0
    dxy20 = (mac.get("DXY") or {}).get("var_20d")
    rows = []
    for a, r in at.items():
        c = closes(P[a]); ks = sorted(c); px = c[ks[-1]]
        ma = lambda n: st.mean(c[k] for k in ks[-n:])
        m20, m50, m200 = ma(20), ma(50), ma(200)
        comp = []
        t = (( 1 if px > m20 else -1) + (1 if m20 > m50 else -1) + (1 if px > m200 else -1)) / 3
        comp.append(("Tendência", t, f"preço {'acima' if px > m20 else 'abaixo'} da média de 20, {'acima' if px > m200 else 'abaixo'} da de 200 dias; média 20 {'acima' if m20 > m50 else 'abaixo'} da 50"))
        atrp = (r.get("atr14") or 0) / px * 100; v1 = r.get("var_1d") or 0
        comp.append(("Movimento de hoje", clamp(v1 / (1.5 * atrp)) if atrp else 0, f"{v1:+.2f}% hoje = {abs(v1) / atrp if atrp else 0:.1f}x a oscilação média diária".replace('.', ',')))
        imp = r.get("vj_imp20")
        comp.append(("Juros (macro)", clamp((imp or 0) / ESC.get(a, 1)), f"{r.get('vj_fator','—')} nos últimos 20 dias empurra o preço {imp:+.2f}%".replace('.', ',') if imp is not None else "sem dado"))
        comp.append(("Dólar (DXY)", clamp((dxy20 or 0) / 2 * DOLAR[a]), f"DXY {dxy20:+.2f}% em 20 dias".replace('.', ',') if dxy20 is not None else "sem dado"))
        cg = [x for x in cot if x["ativo"] == a]
        sc = 0; txt = "sem dado"
        if cg:
            lev = cg[0]; i = lev.get("indice_3a"); sgn = lev.get("sinal_par", 1)
            am = next((x for x in cg if x.get("papel") == "institucional"), None)
            if i is not None and i >= 80: sc = -(i - 80) / 20; txt = f"{lev['grupo'].split(' (')[0]} muito comprados (índice {i:.0f}): risco de reversão"
            elif i is not None and i <= 20: sc = (20 - i) / 20; txt = f"{lev['grupo'].split(' (')[0]} muito vendidos (índice {i:.0f}): espaço para alta"
            else:
                ref = am or lev; dv = ref.get("var_semana") or 0; sc = 0.3 if dv > 0 else -0.3 if dv < 0 else 0
                txt = f"posição neutra (índice {i:.0f}); {ref['grupo'].split(' (')[0].lower()} {'aumentaram' if dv > 0 else 'reduziram'} compra na semana"
            sc *= sgn
            if sgn < 0: txt += " (futuro da moeda: sinal invertido para o par)"
        comp.append(("COT", clamp(sc), txt))
        comp.append(("Risco (VIX/F&G)", clamp(RISCO[a] * risk_off), f"ambiente {'de aversão a risco' if risk_off > 0.2 else 'de apetite a risco' if risk_off < -0.2 else 'neutro'} (VIX percentil {vixp:.0f}, F&G {fg:.0f})" if vixp is not None and fg is not None else "sem dado"))
        sn = r.get("saz_mes10_sinal"); ac = r.get("saz_mes10_acerto")
        comp.append(("Sazonalidade", (1 if sn == "alta" else -1 if sn == "baixa" else 0) * (abs(ac - 50) / 50 if ac is not None else 0) * 2 if sn != "inconclusivo" else 0,
                     f"mês atual nos últimos 10 anos: subiu {ac:.0f}% ({'viés de ' + sn if sn != 'inconclusivo' else 'inconclusivo'})" if ac is not None else "sem dado"))
        z = r.get("vj_z"); r2 = r.get("vj_r2") or 0
        comp.append(("Valor justo", clamp(-(z or 0) / 2) if r2 >= 0.3 else 0, (f"preço {'abaixo' if (z or 0) < 0 else 'acima'} do justo (z {z:+.1f}, R² {r2:.2f})" + ("" if r2 >= 0.3 else ": relação fraca, peso zero")).replace('.', ',') if z is not None else "sem dado"))
        tot = sum(PESOS[n] * clamp(v) for n, v, _ in comp)
        score = round(50 + tot / 2)
        rows.append({"ativo": a, "score": score, "vies": "Altista" if score >= 60 else "Baixista" if score <= 40 else "Neutro",
                     "componentes": [{"fator": n, "peso": PESOS[n], "sinal": rnd(clamp(v), 2), "pontos": rnd(PESOS[n] * clamp(v) / 2, 1), "leitura": l} for n, v, l in comp]})
    save("mi_score.json", rows)
    # resumo compacto para a IA da tarefa
    ag = [x for x in ler("mi_agenda.json") if x["impacto"] == "Alto"][:15]; nw = ler("mi_noticias.json")[:30]
    with open(os.path.join(OUT, "digest.txt"), "w") as f:
        f.write(f"Data {NOW:%d/%m/%Y %H:%M} BRT. F&G {fg}, VIX pctil {vixp}, DXY 20d {dxy20}%\n")
        for x in rows:
            r = at[x["ativo"]]
            f.write(f"\n{x['ativo']}: preço {r['preco']} (1d {r['var_1d']}%, 5d {r['var_5d']}%, 20d {r['var_20d']}%)\n")
            fx_ = next((y for y in ler("mi_faixa.json") if y["ativo"] == x["ativo"]), None)
            if fx_:   # MESMO roteiro para todos os ativos (pedido do dono 24/11/2026): σ, dia fixo, semana fixa, agora, lateralidade, resto do dia
                m_ = fx_.get("mapa") or {}; pd_ = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "data", "padrao.json")))
                lt_ = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "data", "lateralidade.json"))).get(x["ativo"]) or {}
                dn_ = (pd_.get("dia_normal") or {}).get(x["ativo"]); ce_ = (pd_.get("cedo") or {}).get(x["ativo"]); cs_ = fx_["preco"]
                T_ = m_.get("teto")
                f.write(f"  [σ] fonte: {fx_.get('fonte')}; vol. {fx_['iv']}% ({(fx_.get('nivel') or {}).get('txt', '')}). " + ("\n" if T_ else "Teste: o dia fecha dentro de ±1σ em ~77–83% das vezes e de ±2σ em ~96–99%.\n"))
                if m_.get("ab_dia"):
                    ab, sd = m_["ab_dia"], m_["sd_dia"]; fd = fx_["faixas"][0]; fs = fx_["faixas"][1]; z_ = math.log(m_["preco"] / ab) / sd
                    f.write(f"  [DIA, FIXO desde a abertura {m_.get('dia_ini')}] abertura {ab}{' (ESTIMADA: sem a barra de abertura; avise)' if m_.get('ab_estimada') else ''}; ")
                    if T_:
                        t5_, t8_, t9_ = T_["faixas"]
                        f.write(f"faixa em que o preço NÃO SAI por nenhum dos dois lados: em 80% das sessões {t8_['baixo']}–{t8_['cima']}; em 95% {t9_['baixo']}–{t9_['cima']}; dia normal (50%) {t5_['baixo']}–{t5_['cima']}")
                    else: f.write(f"±1σ {fd['s1'][0]}–{fd['s1'][1]}; ±2σ {fd['s2'][0]}–{fd['s2'][1]}")
                    if dn_ and not T_: f.write(f"; dia normal (metade dos dias) ±{dn_['q50']}σ = {ab * (math.exp(dn_['q50'] * sd) - 1):.5g}; 9 em 10 dias dentro de ±{dn_['q90']}σ")
                    f.write(f"\n  [SEMANA, FIXA] abertura {m_['ab_sem']}; ±1σ {fs['s1'][0]}–{fs['s1'][1]}; ±2σ {fs['s2'][0]}–{fs['s2'][1]}\n")
                    if m_.get("max_dia") is None: f.write(f"  [AGORA] preço {m_['preco']}. Abertura ESTIMADA: não diga posição em σ, toque, máxima, mínima nem rompimento.\n")
                    else: f.write(f"  [AGORA] preço {m_['preco']} = {z_:+.2f}σ da abertura; máx. do dia {m_['max_dia']} ({math.log(m_['max_dia'] / ab) / sd:+.2f}σ), mín. {m_['min_dia']} ({math.log(m_['min_dia'] / ab) / sd:+.2f}σ)\n")
                else:   # sem mapa (NAS100): faixa pelo VXN a partir do preço de agora (testes/faixa_vxn.py)
                    fd, fs = fx_["faixas"][0], fx_["faixas"][1]
                    f.write(f"  [FAIXA, a partir do preço de agora {cs_} (sem abertura fixa)] dia ±1σ {fd['s1'][0]}–{fd['s1'][1]}; ±2σ {fd['s2'][0]}–{fd['s2'][1]}; semana ±1σ {fs['s1'][0]}–{fs['s1'][1]}; ±2σ {fs['s2'][0]}–{fs['s2'][1]}\n")
                if lt_:
                    P_ = lt_.get("persistencia") or {}; lt2 = fx_.get("lateral") or {}; hoje_ = NOW.date(); wd = hoje_.weekday()
                    pay_dia = wd == 4 and hoje_.day <= 7; pay_sem = wd < 5 and (hoje_ + dt.timedelta(days=4 - wd)).day <= 7
                    f.write(f"  [LATERALIDADE] em {lt_['dias']} dias: {lt_['pct_estreito']}% estreitos, {lt_['pct_largo']}% largos. ")
                    if lt2.get("estado"): f.write(f"Ontem foi {lt2['estado']} ({lt2['rel'] * 100:.0f}% do normal): chance de hoje ser estreito {P_.get('estreito_hoje_dado_estreito_ontem') if lt2['estado'] == 'estreito' else P_.get('estreito_hoje_dado_largo_ontem') if lt2['estado'] == 'largo' else lt_['pct_estreito']}% (média {lt_['pct_estreito']}%). ")
                    f.write(("HOJE É DIA DE PAYROLL (1ª sexta): dia estreito é raro. " if pay_dia else "Esta é a semana do payroll. " if pay_sem else "") + "Dia da semana e semana do mês não mudam nada.\n")
                if ce_ and m_.get("amp_cedo") is not None:
                    g_ = 2 if m_["amp_cedo"] >= ce_["corte_alto"] else 0 if m_["amp_cedo"] < ce_["corte_baixo"] else 1
                    f.write(f"  [RESTO DO DIA] Ásia+Londres andaram {m_['amp_cedo']}σ: {['pouco (resto tende a ser pequeno)', 'normal', 'muito (resto tende a ser grande)'][g_]}.\n")
            rg_ = next((y for y in ler("mi_regime.json") if y["ativo"] == x["ativo"]), None)
            if rg_: f.write("  regime 26 semanas: " + "; ".join(f"{y['fator']} corr {y['corr26']}{' (quebrou)' if y['quebrou'] else ''}" for y in rg_["fatores"]) + "\n")
            if x["ativo"] in ("EURUSD", "GBPUSD", "USDCHF"): f.write("  [OPÇÕES] o σ vem das opções de balcão (DTCC, negócios das últimas 24 h); sem paredes neste ativo.\n")
            if x["ativo"] in ("XAUUSD", "USDJPY"):
                pw_ = next((y for y in ler("mi_paredes.json") if y["ativo"] == x["ativo"]), None)
                if not pw_ or pw_.get("sem_dado"): f.write("  [OPÇÕES] call wall e put wall da CME: SEM DADO. Não cite nível de opções.\n")
                else:
                    def lado_(l, nm):
                        w = pw_.get(l)
                        if not w: return f"{nm}: sem dado"
                        t = f"{nm} {w['nivel']}"
                        if pw_.get("rompida_" + l):
                            w2 = pw_.get(l + "2"); t += f" (ROMPIDA; 2ª {nm} {w2['nivel']})" if w2 else " (ROMPIDA; sem outra dentro de 1σ semanal)"
                        return t
                    txt_ = f"  [OPÇÕES] CME, boletim de {pw_['pregao']}, fixas até o próximo boletim, referência sem teste: {lado_('call', 'call wall')}; {lado_('put', 'put wall')}."
                    for l_ in ("call", "put"):
                        ls_ = pw_.get("fora_" + l_) or []
                        txt_ += (f" {l_.capitalize()} grande fora da faixa (entre 1σ e 2σ da semana, mais contratos que a {l_} wall): " + ", ".join(f"{y['nivel']} ({y['oi']} contratos)" for y in ls_) + ".") if ls_ else f" Nenhuma {l_} grande fora da faixa."
                    if x["ativo"] == "XAUUSD":
                        g_ = pw_.get("gld") or {}
                        if g_.get("sem_dado") or not g_: txt_ += " GLD sem dado."
                        else:
                            ditos = []
                            for l_, nm in (("call", "call wall"), ("put", "put wall")):
                                for c_ in (l_, l_ + "2"):
                                    if c_ in g_.get("coincide", {}): ditos.append(f"a {'2ª ' if c_.endswith('2') else ''}{nm} da CME coincide com o GLD ({g_['coincide'][c_]})")
                                for k_ in (l_, l_ + "2"):
                                    if g_.get(k_) and g_[k_]["nivel"] not in g_.get("coincide", {}).values(): ditos.append(f"{'2ª ' if k_.endswith('2') else ''}{nm} só do GLD em {g_[k_]['nivel']}" + (" (rompida)" if g_.get("rompida_" + k_) else ""))
                            txt_ += f" Complemento GLD (foto de {g_['hora']}): " + ("; ".join(ditos) or "sem parede dentro de 1σ semanal") + "."
                    f.write(txt_ + "\n")
        rd = {k: mac.get(k) for k in ("Liquidez líquida Fed", "VIX ÷ VIX 3 meses", "MOVE (vol. de Treasuries)", "Condições financeiras (NFCI)", "US2Y", "US10Y", "Juro real 10a", "Spread 2a EUA−Alemanha")}
        f.write("\nRadar institucional e juros: " + "; ".join(f"{k} {v['valor']} (20d {v['var_20d']}{v['unidade_var']}, pctil 1a {v['pctil_1a']})" for k, v in rd.items() if v) + "\n")
        eu = ler("mi_eua.json")
        if eu: f.write("Últimos dados oficiais dos EUA (período de referência): " + "; ".join(f"{x['evento']} {x['periodo']} = {x['valor']}{x['unidade']}" for x in eu) + "\n")
        f.write("\nRed folder da semana (BRT):\n" + "\n".join(f"  {x['quando']} {x['moeda']} {x['evento']} prev {x['previsao']} ant {x['anterior']}" for x in ag))
        f.write("\nManchetes:\n" + "\n".join(f"  [{x['fonte']}] {x['titulo']}" for x in nw) + "\n")
b_score()

# ---------------------------------------------------------------- registro diário para o modelo do Nasdaq (1 linha por dia útil; nunca apaga)
@bloco("Diário quant (Nasdaq)")
def b_quant():
    if NOW.weekday() >= 5: return
    hoje = NOW.date().isoformat()
    mac = {r["serie"]: r for r in ler("mi_macro.json")}
    feriados = FERIADOS_EUA   # bolsa dos EUA fechada
    linha = {"data": hoje, "hora": NOW.strftime("%H:%M"), "feriado_eua": hoje in feriados}
    datas = {}
    for k, s in (("vix", "VIX"), ("vix_vix3m", "VIX ÷ VIX 3 meses"), ("move", "MOVE (vol. de Treasuries)"), ("us2y", "US2Y"), ("us10y", "US10Y"),
                 ("juro_real", "Juro real 10a"), ("dxy", "DXY"), ("hyg", "Crédito HY (HYG)"), ("liquidez_liquida", "Liquidez líquida Fed")):
        r = mac.get(s) or {}; linha[k] = r.get("valor"); datas[k] = r.get("data")
    ff = next((r for r in ler("mi_dolar.json") if r["serie"].startswith("Fed Funds implícito")), {})
    linha["fed_funds_implicito"] = ff.get("valor"); linha["fed_funds_contrato"] = ff.get("serie"); datas["fed_funds_implicito"] = ff.get("data")
    linha["eventos_usd_alto"] = [f"{x['hora']} {x['evento']}" for x in ler("mi_agenda.json") if x.get("moeda") == "USD" and x.get("impacto") == "Alto" and x.get("data") == hoje]
    linha["fear_greed"] = FG.get("fg")
    cot = next((x for x in ler("mi_cot.json") if x["ativo"] == "NAS100" and x.get("papel") == "especulativo"), {})
    linha["cot_nas_alavancados_indice"] = cot.get("indice_3a"); datas["cot"] = cot.get("data")
    at = next((x for x in ler("mi_ativos.json") if x["ativo"] == "NAS100"), {})
    for k in ("preco", "var_1d", "var_5d", "var_20d", "var_ano"): linha["nas_" + k] = at.get(k)
    datas["nas"] = at.get("data"); linha["datas"] = datas   # data de cada série, para o teste não olhar o futuro
    h = {r["data"]: r for r in ler("mi_quant_diario.json")}; h[hoje] = linha
    save("mi_quant_diario.json", [h[k] for k in sorted(h)])
b_quant()

def pregao_esperado(agora):
    """Último pregão dos EUA cujo boletim da CME já deveria ter chegado (cobrança a partir das 12h30 de Brasília do dia útil seguinte)."""
    util = lambda d: d.weekday() < 5 and d.isoformat() not in FERIADOS_EUA
    a = agora.astimezone(BRT); d = a.date()
    if not (util(d) and (a.hour, a.minute) >= (12, 30)):   # hoje ainda não cobra: vale o que já era devido no dia útil anterior
        d -= dt.timedelta(days=1)
        while not util(d): d -= dt.timedelta(days=1)
    d -= dt.timedelta(days=1)
    while not util(d): d -= dt.timedelta(days=1)
    return d

@bloco("Boletim da CME (chegada)")
def b_boletim():
    esp = pregao_esperado(NOW).isoformat(); falta = []
    for arq, nome in (("ouro_boletim.json", "ouro"), ("iene_boletim.json", "iene")):
        b = ler(arq); tem = b[0]["data_pregao"] if b else None
        if not tem or tem < esp: falta.append(f"{nome} parado em {tem}, esperado {esp}")
    if falta: raise ValueError("; ".join(falta))
b_boletim()

@bloco("Tamanho dos arquivos")
def b_tamanho():
    # o GitHub recusa arquivo acima de 100 MB e a coleta inteira falha (28/11): avisa bem antes
    grandes = [f"{n} {os.path.getsize(os.path.join(OUT, n)) / 1e6:.0f} MB" for n in os.listdir(OUT)
               if os.path.isfile(os.path.join(OUT, n)) and os.path.getsize(os.path.join(OUT, n)) > 40e6]
    if grandes: raise ValueError("perto do limite de 100 MB: " + ", ".join(grandes))
b_tamanho()

# ---------------------------------------------------------------- painel geral (uma linha) + status
ag = [r for r in ler("mi_agenda.json") if r["impacto"] == "Alto" and r["data"] == NOW.date().isoformat()]
g, h = goldbach(NOW.date())
geral = {"gerado_em": NOW.strftime("%Y-%m-%d %H:%M"), "red_hoje": len(ag), "ouro_spot": SPOT,
         "red_hoje_txt": " · ".join(f'{r["hora"]} {r["moeda"]} {r["evento"]}' for r in ag[:6]),
         "goldbach_hoje": ("★ Goldbach + Hopiplaka" if g and h else "Goldbach" if g else "Hopiplaka" if h else "nenhum"), **FG}
save("mi_geral.json", [geral])
save("mi_status.json", STATUS)
print(json.dumps(STATUS, ensure_ascii=False, indent=1))
