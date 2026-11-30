"""PLACAR (30/11/2026, pedido do dono): onde o preço segurou. Todo dia registra os maiores níveis das opções do ouro ANTES do preço
chegar, confere com as barras de 5 min e compara com níveis SORTEADOS (mesmo lado, distância parecida). Só gravação e conferência:
não é sinal. Funções puras; quem baixa os dados é o coletor.

Regra (dono, 30/11): cada nível é uma ZONA de US$ 3 para mais e para menos. O preço precisa vir de fora (mais de US$ 4) e entrar nela.
"Segurou" = voltou US$ 5 para fora da zona (8 do nível) sem passar mais de 3 do nível (2ª medida: voltou 10 do nível sem passar 5).
Empate na mesma barra conta como passou."""
import datetime as dt, math, random
from zoneinfo import ZoneInfo

NY, BRT = ZoneInfo("America/New_York"), ZoneInfo("America/Sao_Paulo")
VERSAO = 3
ZONA = 3.0   # US$ para cada lado do nível
REGRAS = (("r5", ZONA + 5.0, ZONA), ("r10", 10.0, 5.0))   # (nome, distância do nível para segurar, quanto além para passar)
GRUPOS = ("cme_parede", "cme_grande", "gld_parede", "gld_grande", "cme_flip", "gld_flip")
UM_POR_SESSAO = ("cme_flip", "gld_flip")   # o flip anda durante o dia: vale o primeiro registrado

def sessao(agora):
    """(dia, início, fim) da sessão do ouro em andamento: 18h NY da véspera às 17h NY."""
    ny = agora.astimezone(NY); d = (ny + dt.timedelta(hours=6)).date()
    ini = dt.datetime.combine(d - dt.timedelta(days=1), dt.time(18), NY).timestamp()
    return d, ini, dt.datetime.combine(d, dt.time(17), NY).timestamp()

def candidatos(w, preco, n_grandes=4, alcance=150.0):
    """Níveis reais de uma linha do mi_paredes: paredes (inclui 2ª e grandes fora da faixa) e as maiores barras de cada lado."""
    out = []
    def poe(grupo, nivel, contratos):
        if abs(nivel - preco) <= alcance and not any(x["grupo"] == grupo and abs(x["nivel"] - nivel) <= 3 for x in out):
            out.append({"grupo": grupo, "nivel": round(nivel, 1), "contratos": int(contratos)})
    g = w.get("gld") or {}
    for fonte, o in (("cme", w), ("gld", {} if g.get("sem_dado") else g)):
        for k in ("call", "put", "call2", "put2"):
            if o.get(k): poe(fonte + "_parede", o[k]["nivel"], o[k]["oi"])
        for k in ("fora_call", "fora_put"):
            for x in o.get(k) or []: poe(fonte + "_parede", x["nivel"], x["oi"])
        barras = o.get("barras") or []
        for lado in (1, -1):
            top = sorted((b for b in barras if (b[0] - preco) * lado > 0), key=lambda b: -(b[1] + b[2]))[:n_grandes]
            for b in top:
                if not any(x["grupo"] == fonte + "_parede" and abs(x["nivel"] - b[0]) <= 3 for x in out):
                    poe(fonte + "_grande", b[0], b[1] + b[2])
    for fonte, nivel in (w.get("flips") or {}).items():
        if nivel: poe(fonte + "_flip", nivel, 0)
    return out

def sorteados(real, ref, todos, semente, n=10):
    """Níveis de comparação: mesmo lado do preço e distância parecida, a mais de duas zonas de qualquer nível real."""
    rnd = random.Random(semente); d = abs(real - ref); lado = 1 if real >= ref else -1; out = []
    for _ in range(400):
        x = round(ref + lado * rnd.uniform(max(3.0, 0.7 * d - 8), 1.3 * d + 8), 1)
        if all(abs(x - y) > 2 * ZONA for y in todos): out.append(x)
        if len(out) == n: break
    return out

def avalia(nivel, barras):
    """barras = [(epoch, abertura, máxima, mínima, fechamento)] depois do registro. Só o 1º toque conta."""
    s = 0; toque = None
    for i, (t, a, h, l, c) in enumerate(barras):
        if s == 0:
            if abs(a - nivel) > ZONA + 1: s = 1 if a > nivel else -1
            else:
                if abs(c - nivel) > ZONA + 1: s = 1 if c > nivel else -1
                continue
        if (s > 0 and l <= nivel + ZONA) or (s < 0 and h >= nivel - ZONA): toque = i; break
        if (c - nivel) * s < 0: s = -s   # pulou o nível sem barra encostando (buraco de preço): volta a vigiar do outro lado
    if toque is None: return None
    res = {"toque": int(barras[toque][0]), "lado": "piso" if s > 0 else "teto"}
    for nome, volta, passa in REGRAS:
        res[nome] = "aberto"
        for j, (t, a, h, l, c) in enumerate(barras[toque:]):
            contra = nivel - l if s > 0 else h - nivel
            favor = (c - nivel) * s if j == 0 else (h - nivel if s > 0 else nivel - l)   # na barra do toque só o fechamento vem depois
            if contra > passa: res[nome] = "passou"; break
            if favor >= volta: res[nome] = "segurou"; break
    melhor = 0.0
    for j, (t, a, h, l, c) in enumerate(barras[toque:]):
        if (nivel - l if s > 0 else h - nivel) > ZONA: break
        melhor = max(melhor, (c - nivel) * s if j == 0 else (h - nivel if s > 0 else nivel - l))
    res["reacao"] = round(melhor, 1)
    return res

def atualiza(regs, w, barras, agora):
    """Registra os níveis da sessão atual e reavalia tudo o que as barras cobrem. Devolve a lista nova."""
    d, ini, fim = sessao(agora); dia = d.isoformat()
    regs = [r for r in regs if r.get("v") == VERSAO]
    if w and not w.get("sem_dado") and d.weekday() < 5 and w.get("preco"):
        cand = candidatos(w, w["preco"])
        todos = [x["nivel"] for x in cand] + [x["nivel"] for x in regs if x["sessao"] == dia and x["grupo"] in GRUPOS]
        for c in cand:
            if any(x["sessao"] == dia and x["grupo"] == c["grupo"] and (c["grupo"] in UM_POR_SESSAO or abs(x["nivel"] - c["nivel"]) <= 3) for x in regs): continue
            desde = int(max(ini, agora.timestamp())); ref = w["preco"]   # vale só para o preço DEPOIS do registro (nunca olha para trás)
            regs.append({"v": VERSAO, "sessao": dia, "desde": desde, "grupo": c["grupo"], "nivel": c["nivel"], "contratos": c["contratos"], "res": None})
            for x in sorteados(c["nivel"], ref, todos, f"{dia}|{c['grupo']}|{round(c['nivel'])}"):
                regs.append({"v": VERSAO, "sessao": dia, "desde": desde, "grupo": "sorteado", "de": c["grupo"], "nivel": x, "res": None})
    for r in regs:
        f = dt.datetime.combine(dt.date.fromisoformat(r["sessao"]), dt.time(17), NY).timestamp()
        if not barras or barras[0][0] > r["desde"] + 3600 * 12: continue   # sessão antiga, fora das barras: fica como está
        seg = [b for b in barras if r["desde"] <= b[0] < f]
        if seg: r["res"] = avalia(r["nivel"], seg)
    return regs

def wilson(k, n):
    if not n: return None
    p = k / n; z = 1.96; den = 1 + z * z / n; c = (p + z * z / (2 * n)) / den; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(100 * (c - h)), round(100 * (c + h))]

def resumo(regs, agora):
    d = sessao(agora)[0].isoformat()
    linhas = []
    for g in GRUPOS + ("sorteado",):
        L = {"grupo": g}
        for nome, *_ in REGRAS:
            v = [r["res"][nome] for r in regs if r["grupo"] == g and r["res"] and r["res"][nome] != "aberto"]
            k = v.count("segurou"); L[nome] = {"n": len(v), "segurou": k, "pct": round(100 * k / len(v)) if v else None, "ic": wilson(k, len(v))}
        linhas.append(L)
    hoje = sorted(({"nivel": r["nivel"], "grupo": r["grupo"], "contratos": r.get("contratos"), **r["res"]}
                   for r in regs if r["sessao"] == d and r["grupo"] in GRUPOS and r["res"]), key=lambda x: x["toque"])
    for x in hoje: x["hora"] = dt.datetime.fromtimestamp(x["toque"], BRT).strftime("%H:%M")
    ses = sorted({r["sessao"] for r in regs if r["res"]})
    return [{"sessao": d, "sessoes": len(ses), "desde": ses[0] if ses else None, "minimo": 40, "grupos": linhas, "hoje": hoje}]
