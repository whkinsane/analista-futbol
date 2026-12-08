#!/usr/bin/env python3
"""Descarga CSV gratuitos de football-data.co.uk, calcula predicciones (Poisson)
y guarda data/predictions.json y data/history.json. Solo biblioteca estándar."""
import csv, io, json, math, os, sys, time, unicodedata, urllib.request
from datetime import date, datetime, timedelta, timezone

BASE = "https://www.football-data.co.uk"
DIVS = {"E0": ("Inglaterra", "Premier League"), "E1": ("Inglaterra", "Championship"), "E2": ("Inglaterra", "League One"),
        "E3": ("Inglaterra", "League Two"), "EC": ("Inglaterra", "Conference"), "SC0": ("Escocia", "Premiership"),
        "SC1": ("Escocia", "Championship"), "SC2": ("Escocia", "League One"), "SC3": ("Escocia", "League Two"),
        "D1": ("Alemania", "Bundesliga"), "D2": ("Alemania", "2. Bundesliga"), "SP1": ("España", "LaLiga"),
        "SP2": ("España", "Segunda División"), "I1": ("Italia", "Serie A"), "I2": ("Italia", "Serie B"),
        "F1": ("Francia", "Ligue 1"), "F2": ("Francia", "Ligue 2"), "N1": ("Países Bajos", "Eredivisie"),
        "B1": ("Bélgica", "Pro League"), "P1": ("Portugal", "Primeira Liga"), "T1": ("Turquía", "Süper Lig"),
        "G1": ("Grecia", "Super League")}
HOR = 7  # días hacia adelante
FD_KEY = os.environ.get("FOOTBALL_DATA_KEY", "").strip()  # clave gratuita de football-data.org (secreto de GitHub)
FD_COMP = {"CL": ("Europa", "UEFA Champions League"), "CLI": ("Sudamérica", "Copa Libertadores"),
           "BSA": ("Brasil", "Brasileirão Serie A")}
ALIAS = {"manchester city": "man city", "manchester united": "man united", "tottenham hotspur": "tottenham",
         "newcastle united": "newcastle", "paris saint germain": "paris sg", "bayern munchen": "bayern munich",
         "borussia dortmund": "dortmund", "bayer 04 leverkusen": "leverkusen", "atletico de madrid": "ath madrid",
         "club atletico de madrid": "ath madrid", "ac milan": "milan", "internazionale milano": "inter",
         "sporting clube de portugal": "sporting", "sl benfica": "benfica", "olympique de marseille": "marseille",
         "as monaco": "monaco", "club brugge kv": "club brugge", "eintracht frankfurt": "ein frankfurt",
         "borussia monchengladbach": "m gladbach", "wolverhampton wanderers": "wolves", "psv": "psv eindhoven",
         "olympique lyonnais": "lyon", "royal union saint gilloise": "st gilloise", "sc braga": "braga",
         "rb leipzig": "rb leipzig", "real sociedad de futbol": "sociedad", "athletic club": "ath bilbao"}
STOP = {"fc", "cf", "afc", "sc", "ac", "as", "ssc", "fk", "sk", "kv", "sl", "bc", "cp", "club", "de", "the", "1899", "04", "1909", "clube", "fk"}


def get(url, headers=None):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8-sig", "ignore")
    except Exception as e:
        print("No disponible:", url, e, file=sys.stderr)
        return None


def pdate(s):
    for f in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s.strip(), f).date()
        except Exception:
            pass


def fl(r, k):
    try:
        return float(r[k])
    except Exception:
        return None


def rows(txt):
    return [r for r in csv.DictReader(io.StringIO(txt)) if r.get("HomeTeam")] if txt else []


def key(n):
    n = unicodedata.normalize("NFKD", str(n)).encode("ascii", "ignore").decode().lower()
    n = "".join(c if c.isalnum() else " " for c in n)
    return " ".join(w for w in n.split() if w not in STOP)


def resolve(name, ckeys):
    """Empareja el nombre de la API con el nombre del CSV de ligas (solo si es inequívoco)."""
    k = key(name)
    k = ALIAS.get(k, k)
    if k in ckeys:
        return ckeys[k]
    c = [v for kk, v in ckeys.items() if len(k) >= 5 and len(kk) >= 5 and (k in kk or kk in k)]
    return c[0] if len(c) == 1 else None


def blank(**kw):
    m = dict(hc=None, ac=None, hy=None, ay=None, hr=None, ar=None, hst=None, ast=None, hs=None)
    m["as"] = None
    m.update(kw)
    return m


def api_rows(code, data):
    res, fx = [], []
    for x in data.get("matches", []):
        try:
            d = datetime.strptime(x["utcDate"][:10], "%Y-%m-%d").date()
            h, a = x["homeTeam"].get("name"), x["awayTeam"].get("name")
            if not h or not a:
                continue
            sc = x.get("score") or {}
            ft = sc.get("fullTime") or {}
            if x.get("status") == "FINISHED" and sc.get("duration") == "REGULAR" and ft.get("home") is not None and ft.get("away") is not None:
                res.append(blank(div=code, d=d, h=h, a=a, hg=float(ft["home"]), ag=float(ft["away"])))
            elif x.get("status") in ("SCHEDULED", "TIMED"):
                fx.append(dict(div=code, d=d, t=x["utcDate"][11:16] + " UTC", h=h, a=a))
        except Exception:
            continue
    return sorted(res, key=lambda m: m["d"]), fx


def norm(r, div):
    d = pdate(r.get("Date", ""))
    hg, ag = fl(r, "FTHG"), fl(r, "FTAG")
    if not d or hg is None or ag is None:
        return None
    return dict(div=div, d=d, h=r["HomeTeam"], a=r["AwayTeam"], hg=hg, ag=ag, hc=fl(r, "HC"), ac=fl(r, "AC"),
                hy=fl(r, "HY"), ay=fl(r, "AY"), hr=fl(r, "HR"), ar=fl(r, "AR"), hst=fl(r, "HST"), ast=fl(r, "AST"),
                hs=fl(r, "HS"), **{"as": fl(r, "AS")})


def tot(r, k):
    a = {"G": ("hg", "ag"), "C": ("hc", "ac"), "Y": ("hy", "ay"), "R": ("hr", "ar"), "T": ("hst", "ast"), "S": ("hs", "as")}[k]
    x, y = r.get(a[0]), r.get(a[1])
    return None if x is None or y is None else x + y


def judge(mid, r):
    """True/False según el resultado real; None si falta la estadística."""
    hg, ag = r["hg"], r["ag"]
    t = {"1": hg > ag, "X": hg == ag, "2": hg < ag, "1X": hg >= ag, "X2": hg <= ag, "12": hg != ag,
         "BY": hg > 0 and ag > 0, "BN": not (hg > 0 and ag > 0)}
    if mid in t:
        return t[mid]
    v = tot(r, mid[0])
    if v is None:
        return None
    line = float(mid[2:])
    return v > line if mid[1] == "+" else v < line


def team(ms, t, side):
    out = []
    for m in [m for m in ms if (m["h"] == t and side != "a") or (m["a"] == t and side != "h")][-10:]:
        h = m["h"] == t
        g = lambda a, b: m[a] if h else m[b]
        out.append(dict(gf=g("hg", "ag"), ga=g("ag", "hg"), cf=g("hc", "ac"), ca=g("ac", "hc"), y=g("hy", "ay"),
                        r=g("hr", "ar"), sf=g("hs", "as"), sot=g("hst", "ast")))
    return out


def summ(ps):
    s = {"n": len(ps)}
    for k in ("gf", "ga", "cf", "ca", "y", "r", "sf", "sot"):
        v = [p[k] for p in ps if p[k] is not None]
        s[k] = round(sum(v) / len(v), 2) if v else None
        s[k + "_n"] = len(v)
    s["w"] = sum(p["gf"] > p["ga"] for p in ps)
    s["d"] = sum(p["gf"] == p["ga"] for p in ps)
    s["l"] = s["n"] - s["w"] - s["d"]
    for k, f in (("btts", lambda p: p["gf"] > 0 and p["ga"] > 0), ("o15", lambda p: p["gf"] + p["ga"] > 1.5),
                 ("o25", lambda p: p["gf"] + p["ga"] > 2.5), ("o35", lambda p: p["gf"] + p["ga"] > 3.5)):
        s[k] = round(100 * sum(f(p) for p in ps) / s["n"]) if s["n"] else None
    return s


def pois(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)


def over(mu, line):
    return 1 - sum(pois(mu, k) for k in range(int(line) + 1))


def conf(p, n, cap=False):
    c = "Alta" if p >= .75 and n >= 8 else "Media" if p >= .62 else "Baja"
    return "Media" if cap and c == "Alta" else c


def why(mid, cat, x):
    H, A, hh, aa, ho, ao = x["home"], x["away"], x["hh"], x["aa"], x["ho"], x["ao"]
    r = []
    if cat in ("res", "dc", "btts", "over", "under"):
        r.append(f"Goles esperados del modelo (Poisson): {H} {x['lh']:.2f} y {A} {x['la']:.2f}.")
        r.append(f"{H} como local promedia {hh['gf']} goles a favor y {hh['ga']} en contra ({hh['n']} partidos); "
                 f"{A} como visitante {aa['gf']} y {aa['ga']} ({aa['n']} partidos).")
    if cat in ("res", "dc"):
        r.append(f"Últimos {ho['n']} partidos: {H} {ho['w']}V-{ho['d']}E-{ho['l']}D; {A} {ao['w']}V-{ao['d']}E-{ao['l']}D.")
    if cat == "btts":
        r.append(f"Ambos anotaron en {ho['btts']}% de los últimos partidos de {H} y en {ao['btts']}% de {A}.")
    if cat in ("over", "under"):
        r.append(f"Más de 2.5 goles en {ho['o25']}% de los partidos de {H} y {ao['o25']}% de {A}.")
    if cat == "corners":
        r.append(f"{H} promedia {ho['cf']} corners a favor y {ho['ca']} en contra; {A} {ao['cf']} y {ao['ca']}.")
    if cat == "cards":
        r.append(f"{H} recibe {ho['y']} amarillas y {ho['r']} rojas por partido; {A} {ao['y']} y {ao['r']}.")
    if cat == "shots":
        r.append(f"{H} promedia {ho['sf']} tiros ({ho['sot']} a puerta); {A} {ao['sf']} ({ao['sot']} a puerta).")
    r.append("Riesgo: las estadísticas recientes no garantizan que se repita el comportamiento; "
             "el modelo no conoce bajas, alineaciones ni el contexto del partido.")
    return r


def predict(m, ms, lgh, lga, cap=False, warns=None):
    H, A = m["h"], m["a"]
    hh, aa = summ(team(ms, H, "h")), summ(team(ms, A, "a"))
    hl, al = team(ms, H, None), team(ms, A, None)
    ho, ao = summ(hl), summ(al)
    n = min(hh["n"], aa["n"])
    out = dict(id=f"{m['div']}|{m['d']}|{H}|{A}", div=m["div"], date=str(m["d"]), time=m.get("t", ""), home=H, away=A,
               n=n, ok=n >= 5, stats=dict(h=ho, a=ao, hh=hh, aa=aa, h5=summ(hl[-5:]), a5=summ(al[-5:])), markets=[],
               xg=None, warns=list(warns or []))
    mt = [x for x in ms if {x["h"], x["a"]} == {H, A}][-5:]
    if mt:  # informativo: no entra en el cálculo
        g = lambda x, t: x["hg"] if x["h"] == t else x["ag"]
        out["h2h"] = dict(n=len(mt), hw=sum(g(x, H) > g(x, A) for x in mt), d=sum(g(x, H) == g(x, A) for x in mt),
                          aw=sum(g(x, H) < g(x, A) for x in mt), goals=round(sum(x["hg"] + x["ag"] for x in mt) / len(mt), 2))
    rest = lambda t: next(((m["d"] - x["d"]).days for x in reversed(ms) if t in (x["h"], x["a"]) and x["d"] < m["d"]), None)
    out["rest"] = dict(h=rest(H), a=rest(A))
    if n < 5:
        return out
    ad = lambda x, k, l: (k * x + 3 * l) / (k + 3)
    lh = ad(hh["gf"], hh["n"], lgh) * ad(aa["ga"], aa["n"], lgh) / lgh
    la = ad(aa["gf"], aa["n"], lga) * ad(hh["ga"], hh["n"], lga) / lga
    p1 = px = p2 = by = 0
    tg = [0.0] * 22
    sc = {}
    for i in range(11):
        for j in range(11):
            p = pois(lh, i) * pois(la, j)
            sc[(i, j)] = p
            p1 += p * (i > j); px += p * (i == j); p2 += p * (i < j); by += p * (i > 0 and j > 0); tg[i + j] += p
    s = p1 + px + p2
    p1, px, p2, by = p1 / s, px / s, p2 / s, by / s
    tg = [v / s for v in tg]
    out["score"] = [dict(s=f"{i}-{j}", p=round(v / s, 3)) for (i, j), v in sorted(sc.items(), key=lambda kv: -kv[1])[:3]]
    ov = lambda x: sum(v for k, v in enumerate(tg) if k > x)
    x = dict(home=H, away=A, hh=hh, aa=aa, ho=ho, ao=ao, lh=lh, la=la)
    M = [("1", "res", f"Gana {H}", p1), ("X", "res", "Empate", px), ("2", "res", f"Gana {A}", p2),
         ("1X", "dc", "Doble oportunidad 1X", p1 + px), ("X2", "dc", "Doble oportunidad X2", px + p2),
         ("12", "dc", "Doble oportunidad 12", p1 + p2), ("BY", "btts", "Ambos anotan: Sí", by),
         ("BN", "btts", "Ambos anotan: No", 1 - by)]
    for l in (0.5, 1.5, 2.5, 3.5):
        M.append((f"G+{l}", "over", f"Más de {l} goles", ov(l)))
    for l in (1.5, 2.5, 3.5):
        M.append((f"G-{l}", "under", f"Menos de {l} goles", 1 - ov(l)))

    def extra(k, cat, name, mu, lines, need):
        if mu is None or any(ho[f"{c}_n"] < 5 or ao[f"{c}_n"] < 5 for c in need):
            return
        for l in lines:
            M.append((f"{k}+{l}", cat, f"Más de {l} {name}", over(mu, l)))
            M.append((f"{k}-{l}", cat, f"Menos de {l} {name}", 1 - over(mu, l)))
    g = lambda a, b: None if a is None or b is None else a + b
    cor = None
    if None not in (ho["cf"], ho["ca"], ao["cf"], ao["ca"]):
        cor = (ho["cf"] + ao["ca"] + ao["cf"] + ho["ca"]) / 2
    extra("C", "corners", "corners", cor, (8.5, 9.5, 10.5), ("cf", "ca"))
    extra("Y", "cards", "tarjetas amarillas", g(ho["y"], ao["y"]), (2.5, 3.5, 4.5), ("y",))
    extra("T", "shots", "tiros a puerta", g(ho["sot"], ao["sot"]), (7.5, 8.5), ("sot",))
    extra("S", "shots", "tiros totales", g(ho["sf"], ao["sf"]), (22.5, 24.5), ("sf",))
    if ho["r_n"] >= 5 and ao["r_n"] >= 5:
        pr = 1 - math.exp(-(ho["r"] + ao["r"]))
        M.append(("R+0.5", "cards", "Al menos una tarjeta roja", pr))
    for mid, cat, label, p in M:
        out["markets"].append(dict(id=mid, cat=cat, label=label, p=round(p, 3), conf=conf(p, n, cap), why=why(mid, cat, x)))
    out["lh"], out["la"] = round(lh, 2), round(la, 2)
    if n < 8:
        out["warns"].append(f"Pocos partidos recientes ({n}): la confianza del análisis es limitada.")
    if not any(k["cat"] in ("corners", "cards", "shots") for k in out["markets"]):
        out["warns"].append("Sin estadísticas de corners, tarjetas ni tiros para este partido: la fuente no las trae.")
    if cap:
        out["warns"].append("Mezcla partidos de liga y de competición internacional: la confianza se limita a Media.")
    return out


def main():
    today = date.today()
    y = today.year if today.month >= 7 else today.year - 1
    seasons = [f"{(y - 1) % 100:02d}{y % 100:02d}", f"{y % 100:02d}{(y + 1) % 100:02d}"]
    res = {}
    for div in DIVS:
        ms = []
        for s in seasons:
            ms += [m for m in (norm(r, div) for r in rows(get(f"{BASE}/mmz4281/{s}/{div}.csv"))) if m]
        if ms:
            res[div] = sorted(ms, key=lambda m: m["d"])
    fx = rows(get(f"{BASE}/fixtures.csv"))
    matches, missing = [], []
    api_res, api_fx = {}, []
    if FD_KEY:
        for code, (ctry, cname) in FD_COMP.items():
            txt = get(f"https://api.football-data.org/v4/competitions/{code}/matches", {"X-Auth-Token": FD_KEY})
            try:
                data = json.loads(txt) if txt else None
            except Exception:
                data = None
            if not data or "matches" not in data:
                missing.append(f"{cname}: no disponible (la clave gratuita no la incluye o la fuente falló).")
            else:
                r, f = api_rows(code, data)
                if r or f:
                    api_res[code] = r
                    api_fx += f
            time.sleep(7)  # límite gratuito: 10 llamadas por minuto
    else:
        missing.append("Champions League y otras competiciones de football-data.org: falta la clave gratuita FOOTBALL_DATA_KEY.")
    for r in fx:
        div, d = r.get("Div"), pdate(r.get("Date", ""))
        if div not in res or not d or not (today <= d <= today + timedelta(days=HOR)):
            continue
        ms = res[div]
        lgh = sum(m["hg"] for m in ms) / len(ms) or 1.4
        lga = sum(m["ag"] for m in ms) / len(ms) or 1.1
        matches.append(predict(dict(div=div, d=d, t=r.get("Time", ""), h=r["HomeTeam"], a=r["AwayTeam"]), ms, lgh, lga))
    dom = {}
    for ms_ in res.values():
        for m in ms_:
            dom.setdefault(m["h"], []).append(m)
            dom.setdefault(m["a"], []).append(m)
    ckeys = {key(t): t for t in dom}
    for f in api_fx:
        if not (today <= f["d"] <= today + timedelta(days=HOR)):
            continue
        own = api_res.get(f["div"], [])
        cap, warns = f["div"] == "CL", []
        pool = list(own)
        if cap:
            for T in (f["h"], f["a"]):
                C = resolve(T, ckeys)
                if C:
                    pool += [dict(x, h=T if x["h"] == C else x["h"], a=T if x["a"] == C else x["a"]) for x in dom[C]]
                else:
                    warns.append(f"No se encontraron partidos de liga de {T}: se usan solo partidos de la competición.")
        seen, ms = set(), []
        for x in sorted(pool, key=lambda x: x["d"]):
            kk = (x["d"], x["h"], x["a"])
            if kk not in seen:
                seen.add(kk)
                ms.append(x)
        base = own if len(own) >= 12 else ms
        if not base:
            continue
        lgh = sum(m["hg"] for m in base) / len(base) or 1.4
        lga = sum(m["ag"] for m in base) / len(base) or 1.1
        matches.append(predict(dict(div=f["div"], d=f["d"], t=f["t"], h=f["h"], a=f["a"]), ms, lgh, lga, cap, warns))
    if not res:
        missing.append("No se pudo descargar ningún archivo de resultados.")
    if not fx:
        missing.append("No se pudo descargar fixtures.csv (calendario de próximos partidos).")
    if (not res or not fx) and os.path.exists("data/predictions.json"):
        # No sobrescribir datos buenos con una descarga fallida: se conservan los anteriores.
        print("Fuente no disponible; se conservan los datos anteriores:", missing, file=sys.stderr)
        return
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    os.makedirs("data", exist_ok=True)
    leagues = [dict(div=d, country=DIVS[d][0], name=DIVS[d][1]) for d in DIVS if d in res]
    leagues += [dict(div=c, country=FD_COMP[c][0], name=FD_COMP[c][1]) for c in FD_COMP if c in api_res]
    json.dump(dict(updated=now, source="football-data.co.uk (CSV gratuitos)", leagues=leagues, matches=matches,
                   missing=missing), open("data/predictions.json", "w", encoding="utf-8"), ensure_ascii=False)
    # Historial: guardar picks antes del partido y comprobarlos después
    try:
        hist = json.load(open("data/history.json", encoding="utf-8"))
    except Exception:
        hist = []
    known = {h["id"] for h in hist}
    for m in matches:
        for k in m["markets"]:
            hid = f"{m['id']}|{k['id']}"
            if k["p"] >= .6 and k["id"] != "G+0.5" and hid not in known:
                hist.append(dict(id=hid, div=m["div"], date=m["date"], home=m["home"], away=m["away"], mid=k["id"],
                                 cat=k["cat"], label=k["label"], p=k["p"], conf=k["conf"], saved=now, ok=None))
    idx = {(m["div"], str(m["d"]), m["h"], m["a"]): m for ms in list(res.values()) + list(api_res.values()) for m in ms}
    for h in hist:
        if h["ok"] is None and h["date"] < str(today):
            r = idx.get((h["div"], h["date"], h["home"], h["away"]))
            if r:
                v = judge(h["mid"], r)
                h["ok"] = "nd" if v is None else bool(v)
    json.dump(hist, open("data/history.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{len(matches)} partidos, {len(leagues)} ligas, {len(hist)} picks en historial")


if __name__ == "__main__":
    main()
