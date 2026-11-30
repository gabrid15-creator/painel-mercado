"""Teste sem rede do cone do dia."""
import os, sys, math, json, datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import cone, placar
H = json.load(open(os.path.join(os.path.dirname(__file__), "..", "docs", "data", "padrao.json")))["hora_ouro_sigma_dia"]
w = cone.pesos(H); assert len(w) == 24 and abs(w[-1] - 1) < 1e-9 and all(b > a for a, b in zip(w, w[1:]))
f = {"dia": "2026-12-01", "abertura": 3600.0, "sigma_pct": 2.0, "faixas": [{"p": 50, "k": 1.0}, {"p": 80, "k": 1.5}, {"p": 95, "k": 2.4}]}
_, ini, fim = placar.sessao(dt.datetime(2026, 12, 1, 15, tzinfo=placar.BRT))
def barras(ate, salto=None):
    out = []
    for i in range(int((ate - ini) / 300)):
        p = 3600.0 + (salto[1] if salto and i >= salto[0] else 0)
        out.append((ini + i * 300, p, p + 1, p - 1, p))
    return out
ag = lambda h: dt.datetime.fromtimestamp(ini + h * 3600, placar.BRT)
r = cone.atualiza([], [f], barras(ini + 10.2 * 3600), H, ag(10.2))[0]
assert r["fora_cone"] == {"50": None, "80": None} and not r["encerrada"] and r["completa"] and r["conta"]
assert [m["marco"] for m in r["marcos"]] == ["06h"] and not r["marcos"][0]["saiu80"]
# salto de US$ 40 na 2ª hora: fura o cone da hora (cerca de US$ 20), mas não a faixa do dia (US$ 109)
r = cone.atualiza([], [f], barras(fim, (14, 40)), H, ag(23.5))[0]
assert r["fora_cone"]["80"] is not None and r["fora_cone"]["80"] < 2 and r["fora_dia"] == {"50": False, "80": False} and r["encerrada"]
assert r["andou"] == 42 and r["acima"] == 41 and r["abaixo"] == 1 and r["marcos"] == []   # marco não é criado depois
res = cone.resumo([r])[0]; assert res["acerto"]["sessoes"] == 1 and res["acerto"]["dia"]["80"]["pct"] == 100 and res["acerto"]["cone"]["80"]["pct"] == 0
# antes de 01/12 e com abertura estimada não conta
assert not cone.atualiza([], [dict(f, dia="2026-11-30")], [(b[0] - 86400, *b[1:]) for b in barras(fim)], H, ag(23.5))[0]["conta"]
assert cone.atualiza([], [dict(f, ab_estimada=True)], barras(fim), H, ag(23.5)) == []
# flips no placar: um por sessão
wl = {"preco": 3600.0, "flips": {"cme": 3580.0, "gld": None}}
R = placar.atualiza([], wl, [], ag(2)); assert [x["grupo"] for x in R if x["grupo"] != "sorteado"] == ["cme_flip"]
R = placar.atualiza(R, dict(wl, flips={"cme": 3560.0, "gld": 3590.0}), [], ag(3))
assert sorted(x["grupo"] for x in R if x["grupo"] != "sorteado") == ["cme_flip", "gld_flip"]
print("cone: tudo certo")
