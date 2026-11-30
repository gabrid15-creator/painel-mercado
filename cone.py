"""CONE DO DIA (30/11/2026, pedido do dono): até onde o ouro tende a andar desde a abertura, abrindo com as horas, e anotação diária.

O tamanho no fim do dia é a faixa já testada (mi_faixa_ouro: 50% e 80% da maior distância da abertura). O FORMATO por hora usa o quanto
o ouro costuma andar em cada hora (testes/horas_lateral.py): é estimativa, em teste, medida aqui dia a dia. Não é sinal e não dá direção.
Funções puras; quem baixa os dados é o coletor."""
import datetime as dt, math, statistics as st
from placar import sessao, BRT

HORAS = 23                       # 18h de NY até 17h de NY
CONTA_DESDE = "2026-12-01"       # 30/11 foi o dia em que o desenho foi montado: não entra no acerto
MARCOS = (("06h", 10), ("09h", 13), ("11h", 15))   # cone "de agora", registrado ao vivo (horas desde a abertura)

def pesos(hora_sigma):
    """Fração da variância do dia acumulada ao fim de cada hora desde a abertura. hora_sigma é indexado pela hora de Brasília."""
    v = [hora_sigma[(20 + i) % 24] ** 2 for i in range(HORAS)]; t = sum(v); w = [0.0]
    for x in v: w.append(w[-1] + x / t)
    return w

def peso(w, h):
    h = min(max(h, 0.0), HORAS); i = min(int(h), HORAS - 1)
    return w[i] + (w[i + 1] - w[i]) * (h - i)

def limites(centro, sigma, k, fracao):
    d = k * sigma * math.sqrt(max(fracao, 0.0))
    return centro * math.exp(-d), centro * math.exp(d)

def monta(reg, f, barras, ini, fim, w, agora):
    """reg = registro anterior da sessão (ou None); f = linha do mi_faixa_ouro; barras = [(epoch, a, h, l, c)] da sessão."""
    o, s = f["abertura"], f["sigma_pct"] / 100
    k = {str(x["p"]): x["k"] for x in f["faixas"]}
    ant = reg or {}
    cam, fora = {}, {"50": None, "80": None}
    for t, a, h, l, c in barras:
        hb = (t - ini) / 3600; fim_barra = hb + 5 / 60
        for p in fora:
            lo, hi = limites(o, s, k[p], peso(w, fim_barra))
            if fora[p] is None and (h > hi or l < lo): fora[p] = round(fim_barra, 2)
        i = int(hb * 2); x = cam.get(i)
        cam[i] = [round((i + 1) / 2, 1), max(h, x[1]) if x else h, min(l, x[2]) if x else l, c]
    cam = [[v[0], round(v[1], 2), round(v[2], 2), round(v[3], 2)] for _, v in sorted(cam.items())]
    mx, mn = max(b[2] for b in barras), min(b[3] for b in barras)
    dia_todo = {p: bool(mx > limites(o, s, k[p], 1)[1] or mn < limites(o, s, k[p], 1)[0]) for p in fora}
    tempos = [b[0] for b in barras]
    buraco = max([tempos[0] - ini] + [b - a for a, b in zip(tempos, tempos[1:])])
    encerrada = agora.timestamp() >= fim
    completa = buraco <= 3600 and (not encerrada or fim - tempos[-1] <= 3600)
    marcos = [dict(m) for m in ant.get("marcos", [])]
    h_agora = (agora.timestamp() - ini) / 3600
    for nome, hm in MARCOS:
        if hm <= h_agora < hm + 1 and not any(m["marco"] == nome for m in marcos):
            preco = barras[-1][4]; rest = 1 - peso(w, h_agora)
            m = {"marco": nome, "desde": int(agora.timestamp()), "hora": agora.astimezone(BRT).strftime("%H:%M"), "preco": round(preco, 2)}
            for p in ("50", "80"): m["f" + p] = [round(v, 2) for v in limites(preco, s, k[p], rest)]
            marcos.append(m)
    for m in marcos:
        seg = [b for b in barras if b[0] >= m["desde"]]
        for p in ("50", "80"):
            lo, hi = m["f" + p]; m["saiu" + p] = bool(seg and (max(b[2] for b in seg) > hi or min(b[3] for b in seg) < lo))
    return {"dia": f["dia"], "ini": int(ini), "abertura": o, "sigma_pct": f["sigma_pct"], "k": [k["50"], k["80"]], "w": [round(x, 4) for x in w],
            "caminho": cam, "maxima": round(mx, 2), "minima": round(mn, 2), "andou": round(mx - mn, 1), "acima": round(mx - o, 1), "abaixo": round(o - mn, 1),
            "andou_sigma": round(math.log(mx / mn) / s, 2), "normal": round(o * (math.exp(1.05 * s) - 1), 1),
            "fora_cone": fora, "fora_dia": dia_todo, "marcos": marcos, "encerrada": encerrada, "completa": completa, "feriado": bool(f.get("feriado")),
            "conta": f["dia"] >= CONTA_DESDE and not f.get("ab_estimada") and not f.get("feriado")}

def atualiza(regs, faixas, barras, hora_sigma, agora):
    w = pesos(hora_sigma); d_hoje = sessao(agora)[0].isoformat()
    por = {r["dia"]: r for r in regs}
    for f in faixas:
        if f["dia"] > d_hoje or f.get("ab_estimada") or not f.get("abertura"): continue
        ini = sessao(dt.datetime.combine(dt.date.fromisoformat(f["dia"]), dt.time(15), BRT))
        _, ini, fim = ini
        seg = [b for b in barras if ini <= b[0] < fim]
        if not seg or (barras[0][0] > ini + 3600 and f["dia"] in por): continue   # sessão saiu da janela das barras: fica como está
        por[f["dia"]] = monta(por.get(f["dia"]), f, seg, ini, fim, w, agora)
    return [por[k] for k in sorted(por)][-400:]

def resumo(regs):
    if not regs: return []
    v = [r for r in regs if r["conta"] and r["completa"] and r["encerrada"]]
    taxa = lambda xs: {"n": len(xs), "dentro": sum(xs), "pct": round(100 * sum(xs) / len(xs)) if xs else None}
    ac = {"sessoes": len(v), "minimo": 40,
          "dia": {p: taxa([not r["fora_dia"][p] for r in v]) for p in ("50", "80")},
          "cone": {p: taxa([r["fora_cone"][p] is None for r in v]) for p in ("50", "80")},
          "marcos": {n: {p: taxa([not m["saiu" + p] for r in v for m in r["marcos"] if m["marco"] == n]) for p in ("50", "80")} for n, _ in MARCOS},
          "andou_mediana": round(st.median([r["andou"] for r in v]), 1) if v else None,
          "andou_sigma_mediana": round(st.median([r["andou_sigma"] for r in v]), 2) if v else None}
    cols = ("dia", "andou", "acima", "abaixo", "normal", "andou_sigma", "fora_dia", "fora_cone", "encerrada", "completa", "conta", "feriado")
    return [{"hoje": regs[-1], "acerto": ac, "dias": [{c: r[c] for c in cols} for r in regs[-30:]][::-1]}]
