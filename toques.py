"""TOQUES (30/11/2026, pedido do dono; roteiro de Estratégias em claude/painel/CHECKLIST-PAREDES.md): grava TODO toque nos níveis
registrados pelo placar (paredes, barras grandes e sorteados) com os itens do checklist. Só gravação: não é sinal e não tem peso.
Funções puras; quem baixa os dados é o coletor. Barras: (epoch, abertura, máxima, mínima, fechamento, volume), só as já fechadas.

Sem olhar o futuro: "itens" usa só velas fechadas ANTES da vela do toque e fica congelado na 1ª gravação. "gatilho" olha a vela do
toque e as 6 seguintes (30 min) e anota a hora em que confirmou. "res" é o resultado; "apos_*" mede a partir da hora do gatilho.
Toque = entrar na zona de US$ 3 vindo de mais de 4 (igual ao placar); novo toque só depois de fechar a mais de 8 do nível.
Resultado principal medido a partir da LINHA: m5x5 = anda 5 de volta sem passar 5 (sorteio de Estratégias: 49%); m3x2 (37%)."""
import datetime as dt
import placar as P

Z = P.ZONA
JANELA = 6                      # velas de 5 min depois do toque em que o gatilho pode confirmar
REGRAS = (("m5x5", 5.0, 5.0), ("m3x2", 3.0, 2.0), ("m10x5", 10.0, 5.0))   # (nome, anda de volta, sem passar)
SEM = "sem dado"
sn = lambda v: SEM if v is None else ("sim" if v else "não")
hm = lambda t: dt.datetime.fromtimestamp(t, P.BRT).strftime("%H:%M")
ses = lambda t: P.sessao(dt.datetime.fromtimestamp(t, P.NY))

def toques(nivel, barras, desde, fim):
    """Índices de todas as velas que tocam a zona entre desde e fim, com o lado (+1 piso, -1 teto)."""
    s = 0; armado = True; out = []
    for i, b in enumerate(barras):
        t, a, h, l, c = b[:5]
        if t < desde or t >= fim: continue
        if not armado:
            if abs(c - nivel) > Z + 5: armado = True; s = 1 if c > nivel else -1
            continue
        if s == 0:
            if abs(a - nivel) > Z + 1: s = 1 if a > nivel else -1
            else:
                if abs(c - nivel) > Z + 1: s = 1 if c > nivel else -1
                continue
        if (s > 0 and l <= nivel + Z) or (s < 0 and h >= nivel - Z):
            out.append((i, s)); armado = abs(c - nivel) > Z + 5
            if armado: s = 1 if c > nivel else -1
        elif (c - nivel) * s < 0: s = -s
    return out

def mede(barras, ref, d, volta, passa, completo, primeira_no_fechamento=True):
    """A partir de barras[0]: anda `volta` na direção d antes de passar `passa` contra. Empate na mesma vela conta como passou."""
    for j, b in enumerate(barras):
        h, l, c = b[2], b[3], b[4]
        contra = ref - l if d > 0 else h - ref
        favor = (c - ref) * d if j == 0 and primeira_no_fechamento else (h - ref if d > 0 else ref - l)
        if contra > passa: return "passou"
        if favor >= volta: return "segurou"
    return "nem um nem outro" if completo else None

def medias(c1h):
    if len(c1h) < 200: return {"situacao": SEM}
    m = [round(sum(c1h[-n:]) / n, 1) for n in (20, 50, 200)]
    return {"m20": m[0], "m50": m[1], "m200": m[2], "situacao": "alta" if m[0] > m[1] > m[2] else "baixa" if m[0] < m[1] < m[2] else "misturadas"}

def adx(h1, n=14):
    """ADX de Wilder nas velas de 1 h fechadas."""
    if len(h1) < 3 * n: return None
    tr, pm, mm = [], [], []
    for x, y in zip(h1, h1[1:]):
        up, dn = y[2] - x[2], x[3] - y[3]
        pm.append(up if up > dn and up > 0 else 0.0); mm.append(dn if dn > up and dn > 0 else 0.0)
        tr.append(max(y[2] - y[3], abs(y[2] - x[4]), abs(y[3] - x[4])))
    st, sp, sm = sum(tr[:n]), sum(pm[:n]), sum(mm[:n]); dx = []
    for k in range(n, len(tr)):
        st += tr[k] - st / n; sp += pm[k] - sp / n; sm += mm[k] - sm / n
        a, b = (sp / st, sm / st) if st else (0, 0); dx.append(100 * abs(a - b) / (a + b) if a + b else 0.0)
    v = sum(dx[:n]) / n
    for x in dx[n:]: v += (x - v) / n
    return round(v, 1)

def quatro_horas(h1):
    out = {}
    for t, a, h, l, c, *_ in h1:
        d, ini, _f = ses(t); k = (d, int((t - ini) // 14400))
        if k not in out: out[k] = [t, a, h, l, c]
        else: o = out[k]; o[2] = max(o[2], h); o[3] = min(o[3], l); o[4] = c
    return list(out.values())

def perto_fvg(velas, nivel, quantas):
    """Há vão de 3 velas ainda aberto a até US$ 3 do nível?"""
    if len(velas) < 3: return None
    for i in range(max(2, len(velas) - quantas), len(velas)):
        for lo, hi, alta in ((velas[i-2][2], velas[i][3], True), (velas[i][2], velas[i-2][3], False)):
            if hi <= lo: continue
            if any((v[3] <= lo) if alta else (v[2] >= hi) for v in velas[i+1:]): continue
            if lo - Z <= nivel <= hi + Z: return True
    return False

def referencias(barras, t):
    """Máxima e mínima de ontem, da Ásia (18h a 03h NY) e de Londres (03h a 08h NY) já encerradas na hora t."""
    d, ini, _f = ses(t); out = {}
    ant = [b for b in barras if b[0] < ini]
    if ant:
        d0 = ses(ant[-1][0])[1]; x = [b for b in ant if b[0] >= d0]
        out["ontem"] = (max(b[2] for b in x), min(b[3] for b in x))
    for nome, a, z in (("Ásia", ini, ini + 9 * 3600), ("Londres", ini + 9 * 3600, ini + 14 * 3600)):
        x = [b for b in barras if a <= b[0] < z]
        if x and t >= z: out[nome] = (max(b[2] for b in x), min(b[3] for b in x))
    return out

def dxy_item(dxy, ant, t, s):
    d = [c for tt, c in dxy if tt + 300 <= t]; ult = max((tt for tt, _ in dxy if tt + 300 <= t), default=0)
    if len(d) < 24 or t - ult > 1800 or len(ant) < 24: return {"confirma_reversao": SEM, "divergencia": SEM}
    var = d[-1] - d[-7]
    novo = min(b[3] for b in ant[-6:]) < min(b[3] for b in ant[-24:-6]) if s > 0 else max(b[2] for b in ant[-6:]) > max(b[2] for b in ant[-24:-6])
    junto = max(d[-6:]) > max(d[-24:-6]) if s > 0 else min(d[-6:]) < min(d[-24:-6])
    return {"var_30min_pct": round(100 * var / d[-7], 3), "confirma_reversao": sn(var * s < 0), "divergencia": sn(novo and not junto)}

def itens(r, niveis, barras, i, s, h1, dxy, flips):
    t = barras[i][0]; nivel = r["nivel"]; ant = barras[:i]; d, ini, _f = ses(t)
    h = [b for b in h1 if b[0] + 3600 <= t]
    outra = "gld" if r["grupo"].startswith("cme") else "cme"
    junto = None if r["grupo"] == "sorteado" else any(x["grupo"].startswith(outra) and abs(x["nivel"] - nivel) <= 6 and x["desde"] <= t for x in niveis)
    ref = referencias(ant, t); hoje = [b for b in ant if b[0] >= ini]; vol = sum(b[5] or 0 for b in hoje)
    vwap = sum((b[2] + b[3] + b[4]) / 3 * (b[5] or 0) for b in hoje) / vol if vol else None
    zona = {"ontem": sn(any(abs(nivel - v) <= Z for v in ref["ontem"]) if "ontem" in ref else None),
            "fvg_1h": sn(perto_fvg(h, nivel, 120)), "fvg_4h": sn(perto_fvg(quatro_horas(h), nivel, 60)),
            "vwap": sn(None if vwap is None else abs(nivel - vwap) <= Z), "order_block": SEM}
    v = adx(h); fl = [x for x in flips if x["sessao"] == r["sessao"] and x["grupo"] == "cme_flip" and x["desde"] <= t]
    return {"parede": {"fonte": (r.get("de") or r["grupo"]).split("_")[0], "tipo": (r.get("de") or r["grupo"]).split("_")[-1], "contratos": r.get("contratos"), "cme_e_gld_juntas": SEM if junto is None else sn(junto)},
            "zona": dict(zona, alguma="sim" if "sim" in zona.values() else "não"), "medias_1h": medias([b[4] for b in h]),
            "adx_1h": {"valor": SEM if v is None else v, "faixa": SEM if v is None else "abaixo de 20" if v < 20 else "acima de 25" if v > 25 else "20 a 25"},
            "dxy": dxy_item(dxy, ant, t, s),
            "gama_estimada": SEM if not fl or not ant else ("positivo" if ant[-1][4] > fl[0]["nivel"] else "negativo"),
            "curva_mm": SEM, "net_drift": SEM}

def gatilho(barras, i, s, nivel, completo):
    achou = {}
    for k in range(i, min(i + JANELA + 1, len(barras))):
        t, a, h, l, c = barras[k][:5]
        for nome, (mx, mn) in referencias(barras[:k], t).items():
            if "captura" not in achou and ((l < mn < c) if s > 0 else (h > mx > c)): achou["captura"] = (k, nome)
        topo = next((barras[j][2 if s > 0 else 3] for j in range(k - 3, 1, -1)
                     if all((barras[j][2] >= barras[j+m][2]) if s > 0 else (barras[j][3] <= barras[j+m][3]) for m in (-2, -1, 1, 2))), None)
        if "estrutura_rev" not in achou and topo is not None and (c - topo) * s > 0: achou["estrutura_rev"] = (k, None)
        ant = barras[max(0, k - 15):k]
        atr = sum(max(y[2] - y[3], abs(y[2] - x[4]), abs(y[3] - x[4])) for x, y in zip(ant, ant[1:])) / max(1, len(ant) - 1)
        if ("estrutura_romp" not in achou and len(ant) >= 15 and (c - nivel) * s < -Z
                and abs(c - a) >= 0.6 * (h - l) and h - l >= 1.2 * atr): achou["estrutura_romp"] = (k, None)
        if k >= 2 and k - 2 >= i - 1:
            if "fvg_rev" not in achou and ((l > barras[k-2][2]) if s > 0 else (h < barras[k-2][3])): achou["fvg_rev"] = (k, None)
            if "fvg_romp" not in achou and ((h < barras[k-2][3]) if s > 0 else (l > barras[k-2][2])): achou["fvg_romp"] = (k, None)
    acabou = completo or len(barras) > i + JANELA
    g = {}
    for n in ("captura", "estrutura_rev", "estrutura_romp", "fvg_rev", "fvg_romp"):
        if n in achou:
            k, qual = achou[n]; g[n] = {"ok": "sim", "hora": hm(barras[k][0] + 300), **({"de": qual} if qual else {})}
        else: g[n] = {"ok": "não" if acabou else None}
    return g, achou

def resultado(r, niveis, barras, i, s, achou, completo):
    nivel = r["nivel"]; t = barras[i][0]; seg = barras[i:]; res = {}
    j = None
    for k, b in enumerate(seg):
        if (b[3] <= nivel) if s > 0 else (b[2] >= nivel): j = k; break
        if (b[4] - nivel) * s > Z + 5: break
    res["linha"] = hm(seg[j][0]) if j is not None else None
    if j is not None:
        for nome, volta, passa in REGRAS: res[nome] = mede(seg[j:], nivel, s, volta, passa, completo)
        furo = reac = 0.0; resolvido = quebrou = False
        for k, b in enumerate(seg[j:]):
            contra = nivel - b[3] if s > 0 else b[2] - nivel
            favor = (b[4] - nivel) * s if k == 0 else (b[2] - nivel if s > 0 else nivel - b[3])
            if not resolvido:                       # furo máximo: até o resultado principal sair
                furo = max(furo, contra); resolvido = contra > 5 or favor >= 5
            quebrou = quebrou or contra > 5
            if not quebrou: reac = max(reac, favor)  # maior volta antes de passar US$ 5
        res["furo"] = round(furo, 1); res["reacao"] = round(reac, 1)
    else:
        for nome, *_ in REGRAS: res[nome] = "não chegou na linha" if completo or len(seg) > JANELA else None
    reais = [x["nivel"] for x in niveis if x["desde"] <= t and abs(x["nivel"] - nivel) > 2 * Z]
    for nome, d in (("alvo_rev", s), ("alvo_romp", -s)):
        alvos = [x for x in reais if (x - nivel) * d > 0]
        if not alvos: res[nome] = None; continue
        a = min(alvos, key=lambda x: abs(x - nivel))
        chegou = any((b[2] >= a - Z) if d > 0 else (b[3] <= a + Z) for b in seg[1:])
        res[nome] = {"nivel": a, "chegou": "sim" if chegou else ("não" if completo else None)}
    for nome, chaves, d in (("apos_rev", ("estrutura_rev", "fvg_rev"), s), ("apos_romp", ("estrutura_romp",), -s)):
        ks = [achou[c][0] for c in chaves if c in achou]
        if ks:
            k = min(ks); res[nome] = {"preco": round(barras[k][4], 1), "m5x5": mede(barras[k+1:], barras[k][4], d, 5.0, 5.0, completo, False)}
        else: res[nome] = None
    return res

def atualiza(regs, placar_regs, barras, h1, dxy, agora):
    """Reavalia os toques das sessões cobertas pelas barras de 5 min; o resto fica como está."""
    if not barras: return regs
    chave = lambda r: (r["sessao"], r["grupo"], r.get("de"), r["nivel"], r["toque"])
    antes = {chave(r): r for r in regs}
    validos = [x for x in placar_regs if x.get("v") == P.VERSAO]
    reais = [x for x in validos if x["grupo"] != "sorteado" and x["grupo"] not in P.UM_POR_SESSAO]
    for r in validos:
        if r["grupo"] in P.UM_POR_SESSAO: continue
        f = dt.datetime.combine(dt.date.fromisoformat(r["sessao"]), dt.time(17), P.NY).timestamp()
        if barras[0][0] > r["desde"]: continue
        completo = agora.timestamp() >= f + 300
        sess = [b for b in barras if b[0] < f]; niveis = [x for x in reais if x["sessao"] == r["sessao"]]
        for ordem, (i, s) in enumerate(toques(r["nivel"], sess, r["desde"], f), 1):
            novo = {"v": 1, "sessao": r["sessao"], "grupo": r["grupo"], "de": r.get("de"), "nivel": r["nivel"], "contratos": r.get("contratos"),
                    "toque": int(sess[i][0]), "hora": hm(sess[i][0]), "lado": "piso" if s > 0 else "teto", "ordem": ordem}
            velho = antes.get(chave(novo))
            novo["itens"] = velho["itens"] if velho else itens(r, niveis, sess, i, s, h1, dxy, validos)
            novo["gatilho"], achou = gatilho(sess, i, s, r["nivel"], completo)
            novo["res"] = resultado(r, niveis, sess, i, s, achou, completo); novo["fechado"] = completo
            antes[chave(novo)] = novo
    return sorted(antes.values(), key=lambda r: (r["toque"], r["grupo"], r["nivel"]))
