"""Teste sem rede da régua do intradiário do ouro (falha de 29/11: Yahoo vazio com o mercado fechado)."""
import ast, json, statistics as st, datetime as dt, urllib.parse, os
src = open(os.path.join(os.path.dirname(__file__), "..", "coletor.py")).read()
quero = {"REGUA", "base_vantage", "barras_5m", "regua_intra"}
nos = [n for n in ast.parse(src).body if (getattr(n, "name", None) in quero) or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in quero)]
NOW = dt.datetime(2026, 11, 29, 19, 55); hj = NOW.date(); resp = {}
def get(url, headers=None, timeout=0):
    v = resp["GCG27" if "GCG27" in url else "GC"]
    if v is None: raise TimeoutError("sem resposta")
    q = {"close": [x for _, x in v]} if v else {}
    r = {"indicators": {"quote": [q]}}
    if v: r["timestamp"] = [t for t, _ in v]
    return json.dumps({"chart": {"result": [r]}}).encode()
G = dict(json=json, st=st, dt=dt, urllib=urllib, get=get, NOW=NOW)
exec(compile(ast.Module(nos, []), "coletor", "exec"), G)
def roda(gc, fev, antes={}):
    resp.update({"GC": gc, "GCG27": fev}); G["SPOT"] = {}; G["STATUS"] = []
    G["regua_intra"](hj, 3668.5, antes); return G["SPOT"], G["STATUS"]
b = lambda p: [(i * 300, p + i * 0.1) for i in range(20)]
base = G["base_vantage"](hj)
s, m = roda(b(3668), b(3668)); assert s["base_intra"] == base and not m, (s, m)
ok = s
s, m = roda(b(3639), b(3668)); assert s["base_intra"] == round(base - 29, 1) and m[0]["ok"]
ruim = b(3668)[:-1] + [(19 * 300, 3600)]; s, m = roda(ruim, b(3668)); assert s["base_intra"] == base   # 1 barra torta não muda
for vazio in ([], None):
    s, m = roda(vazio, b(3668), ok); assert s["base_intra"] == base and m[0]["ok"], m
    s, m = roda(vazio, vazio, {}); assert s["base_intra"] == base and not m[0]["ok"]
    s, m = roda(vazio, b(3668), dict(ok, intra_em="2026-11-20 10:00", intra_dif=-29)); assert s["base_intra"] == base and not m[0]["ok"]
    s, m = roda(vazio, b(3668), dict(ok, intra_dif=-29)); assert s["base_intra"] == round(base - 29, 1)
assert abs(3668.5 * s["fator_intra"] - (3668.5 - s["base_intra"])) < 1e-6
print("régua do intradiário: tudo certo")
