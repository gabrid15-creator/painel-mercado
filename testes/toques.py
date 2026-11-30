"""Teste sem rede da gravação dos toques: python3 testes/toques.py"""
import sys, os, datetime as dt, random
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import toques as T, placar as P

b = lambda i, a, h, l, c: (1000 + 300 * i, a, h, l, c, 1)
# dois toques: o 2º só conta depois de fechar a mais de 8 do nível
bs = [b(0,110,111,105,106), b(1,106,106,102,104), b(2,104,106,102,105), b(3,105,112,105,111), b(4,111,111,101,102)]
assert [i for i, s in T.toques(100, bs, 0, 1e12)] == [1, 4], T.toques(100, bs, 0, 1e12)
assert T.mede([b(0,101,101,99,100.5), b(1,100,106,100,105)], 100, 1, 5, 5, False) == "segurou"
assert T.mede([b(0,101,106,99,100.5)], 100, 1, 5, 5, False) is None        # máxima da 1ª vela não conta
assert T.mede([b(0,101,101,94,95)], 100, 1, 5, 5, False) == "passou"
assert T.adx([(0, i, i + 2, i - 1, i + 1) for i in range(60)]) > 25
assert T.perto_fvg([(0,10,11,9,11), (0,11,16,11,15), (0,15,18,14,17)], 12.5, 10) is True

# duas sessões aleatórias: nada pode mudar nos itens quando chegam barras novas (sem olhar o futuro)
ag = dt.datetime(2026, 12, 2, 18, 0, tzinfo=P.NY); ini = int(dt.datetime(2026, 11, 30, 18, 0, tzinfo=P.NY).timestamp())
rnd = random.Random(3); p = 3620.0; bars = []
for k in range(552):
    d_ = 276 * (k // 276); t = ini + (86400 if k >= 276 else 0) + 300 * (k % 276); a = p; p += rnd.gauss(0, 1.6)
    bars.append((t, a, max(a, p) + rnd.random() * 1.5, min(a, p) - rnd.random() * 1.5, p, 10))
h1 = [(ini - 3600 * (400 - i), 3600 + i * .05, 3603 + i * .05, 3597 + i * .05, 3600 + i * .05, 1) for i in range(400)]
dxy = [(x[0], 100 + rnd.gauss(0, .02)) for x in bars]
t2 = ini + 86400 + 300 * 20
pl = [{"v": P.VERSAO, "sessao": "2026-12-02", "grupo": g, "nivel": n, "contratos": 900, "desde": t2}
      for g, n in (("cme_parede", round(bars[330][4] - 4, 1)), ("gld_grande", round(bars[330][4] + 7, 1)), ("cme_flip", 3600.0))]
pl.append({"v": P.VERSAO, "sessao": "2026-12-02", "grupo": "sorteado", "de": "cme_parede", "nivel": round(bars[420][4] + 5, 1), "desde": t2})
fim = T.atualiza([], pl, bars, h1, dxy, ag)
assert fim and all(r["grupo"] != "cme_flip" and r["toque"] >= t2 and r["fechado"] for r in fim), fim
for r in fim:
    corte = next(i for i, x in enumerate(bars) if x[0] == r["toque"]) + 1
    antes = T.atualiza([], pl, bars[:corte], h1, [d for d in dxy if d[0] <= r["toque"]], dt.datetime.fromtimestamp(r["toque"] + 300, P.NY))
    x = next(y for y in antes if y["toque"] == r["toque"] and y["nivel"] == r["nivel"])
    assert x["itens"] == r["itens"], (x["itens"], r["itens"])
    assert r["res"]["m5x5"] is not None
de_novo = T.atualiza(fim, pl, bars, h1, [], ag)
assert len(de_novo) == len(fim) and [r["itens"] for r in de_novo] == [r["itens"] for r in fim]   # congelado, sem duplicar
print("toques: ok", len(fim), "toques de teste")
