"""Teste sem rede do placar: python3 testes/placar.py"""
import sys, os, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import placar as P
b = lambda i, a, h, l, c: (1000 + 300 * i, a, h, l, c)
# vem de cima, entra na zona (102,5) e sai até 108,5: segurou nas 8/3, aberto nas 10/5
r = P.avalia(100, [b(0, 110, 111, 105, 106), b(1, 106, 106, 102.5, 103), b(2, 103, 108.5, 103, 108)])
assert r["lado"] == "piso" and r["r5"] == "segurou" and r["r10"] == "aberto" and r["reacao"] == 8.5, r
# virou a 3,5 do nível: fora da zona, não é toque
assert P.avalia(100, [b(0, 110, 111, 105, 106), b(1, 106, 106, 103.5, 105), b(2, 105, 120, 105, 119)]) is None
# furou até 3 abaixo e voltou: ainda segura; mais de 3: passou
assert P.avalia(100, [b(0, 110, 111, 105, 106), b(1, 106, 106, 97, 99), b(2, 99, 108, 99, 108)])["r5"] == "segurou"
r = P.avalia(100, [b(0, 110, 111, 105, 106), b(1, 106, 106, 96.5, 97)]); assert r["r5"] == "passou", r
# teto: vem de baixo
r = P.avalia(100, [b(0, 90, 95, 89, 94), b(1, 94, 97.5, 94, 97), b(2, 97, 98, 89, 90)]); assert r["lado"] == "teto" and r["r5"] == "segurou" and r["r10"] == "segurou", r
# máxima da barra do toque não conta como volta (veio antes do toque)
r = P.avalia(100, [b(0, 110, 111, 105, 106), b(1, 109, 109, 102.5, 103)]); assert r["r5"] == "aberto", r
assert P.avalia(100, [b(0, 110, 111, 105, 106)]) is None
ag = dt.datetime(2026, 11, 30, 14, 0, tzinfo=P.BRT); d, ini, fim = P.sessao(ag); assert d == dt.date(2026, 11, 30)
w = {"preco": 3620.0, "fixado_em": "28/11 12:45", "call": {"nivel": 3700.0, "oi": 10}, "put": {"nivel": 3550.0, "oi": 9},
     "barras": [[3600.0, 1, 50], [3650.0, 40, 2]], "gld": {"hora": "30/11 12:00", "call": {"nivel": 3674.0, "oi": 5}, "barras": [[3608.5, 30, 60]]}}
bars = [(int(ag.timestamp()) + 300 * i, 3620, 3621, 3607, 3612) for i in range(-3, 3)]
regs = P.atualiza([], w, bars, ag); reais = [x for x in regs if x["grupo"] in P.GRUPOS]
assert len(reais) == 6, reais
assert all(x["desde"] == int(ag.timestamp()) for x in regs)   # nunca olha para antes do registro
assert all(x["res"] is None or x["res"]["toque"] >= x["desde"] for x in regs)
assert P.atualiza([{"sessao": "2026-11-30", "grupo": "cme_grande", "nivel": 1.0}], None, [], ag) == []   # versão antiga sai
assert all(abs(s["nivel"] - r["nivel"]) > 6 for s in regs if s["grupo"] == "sorteado" for r in reais)
n = len(regs); assert len(P.atualiza(regs, w, bars, ag)) == n   # rodar de novo não duplica
assert P.resumo(regs, ag)[0]["grupos"][-1]["grupo"] == "sorteado"
print("placar: ok")
