"""Patentfield API（特許）と Scite MCP（論文・引用）から技術動向レポートを作る。標準ライブラリのみで動く。

  python3 pf_scite/pfs.py fetch   <slug>      Patentfield API から母集団を取得（言語別の検索式 × 最先出願年）
  python3 pf_scite/pfs.py labels  <slug>      Fターム・IPC の件数と分類名称を取得（1 リクエスト）
  python3 pf_scite/pfs.py inspect <slug> [k]  分類辞書の各項目について、出願先別のヒット率とヒット例を表示
  python3 pf_scite/pfs.py analyze <slug>      集計して data/pf_scite/<slug>/result.json を書き、主要な数値を表示
  python3 pf_scite/pfs.py build   <slug>      docs/<out_slug>/index.html を生成

テーマの設定は pf_scite/themes/<slug>/config.json、Scite MCP の集計結果は pf_scite/themes/<slug>/scite/*.json に置く。
Patentfield のトークンは環境変数 PF_TOKEN、またはトークンだけを書いたファイルのパスを PF_TOKEN_FILE で渡す。
トークンと取得した公報データ（data/ 以下）はリポジトリに含めない。
"""
import collections, csv, glob, itertools, json, math, multiprocessing, os, pathlib, re, sys, time, unicodedata, urllib.error, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(os.environ.get("IPL_ROOT", HERE.parent))
API = "https://api.patentfield.com/api/v1/patents/search"
COLS = ["app_doc_id", "pub_id", "country", "app_date", "earliest_app_date", "family_id", "title", "abstract", "en_title", "en_abstract",
        "docdb_applicants", "apm_applicants", "ipcs", "fterms", "citing_count"]
OFFICE_JA = {"JP": "日本", "CN": "中国", "US": "米国", "KR": "韓国", "EP": "欧州特許庁", "WO": "PCT国際出願", "TW": "台湾", "DE": "ドイツ", "IN": "インド",
             "CA": "カナダ", "AU": "オーストラリア", "FR": "フランス", "GB": "英国"}

def tdir(slug): return HERE / "themes" / slug
def cfg(slug): return json.load(open(tdir(slug) / "config.json"))
def ddir(slug):
    p = ROOT / "data" / "pf_scite" / slug; (p / "pf").mkdir(parents=True, exist_ok=True); return p

# ---------- Patentfield API ----------
def token():
    t = os.environ.get("PF_TOKEN") or (pathlib.Path(os.environ["PF_TOKEN_FILE"]).read_text().strip() if os.environ.get("PF_TOKEN_FILE") else "")
    if not t: sys.exit("PF_TOKEN または PF_TOKEN_FILE を設定してください")
    return t

_last = [0.0]
def call(body, interval=16):
    """1 リクエスト送る。レート上限（4 回/分）に合わせて間隔を空ける。"""
    wait = interval - (time.time() - _last[0])
    if wait > 0: time.sleep(wait)
    req = urllib.request.Request(API, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Token {token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r: status, raw = r.status, r.read()
    except urllib.error.HTTPError as e: status, raw = e.code, e.read()
    _last[0] = time.time()
    return status, raw

def date_cond(y0, y1):
    return [{"key": "earliest_app_date", "q": f"{y0}-01-01", "op": ">=", "lop": "and"}, {"key": "earliest_app_date", "q": f"{y1}-12-31", "op": "<=", "lop": "and"}]

def cmd_fetch(slug):
    c = cfg(slug); out = ddir(slug) / "pf"; sent = 0
    for lang, q in c["queries"].items():
        for y in range(c["pat_years"][0], c["pat_years"][1] + 1):
            page = 1
            while True:
                f = out / f"{lang}_{y}_{page}.json"
                if f.exists(): d = json.loads(f.read_text())
                else:
                    status, raw = call({"q": q, "targets": ["title", "abstract"], "limit": 1000, "page": page, "columns": COLS, "sort_keys": ["app_date"], "conditions": date_cond(y, y)}); sent += 1
                    if status == 404: d = {"records": [], "n_hits": 0}
                    elif status != 200: sys.exit(f"ERROR {lang} {y} {page} HTTP {status} {raw[:300].decode('utf8', 'replace')}")
                    else: d = json.loads(raw)
                    f.write_text(json.dumps(d, ensure_ascii=False))
                    st = (d.get("stats") or {}).get("total_request_count", {})
                    print(lang, y, page, "n_hits", d.get("n_hits"), "got", len(d.get("records", [])), "requests today", st.get("in_day"), flush=True)
                if page * 1000 >= (d.get("n_hits") or 0) or not d.get("records"): break
                page += 1
    print("done. requests sent:", sent)

def cmd_labels(slug):
    """Fターム・IPC の上位と分類名称を取得する。config の fterm_rows・ipc_label を書くときの材料。"""
    c = cfg(slug); q = c["queries"].get("ja") or next(iter(c["queries"].values()))
    status, raw = call({"q": q, "targets": ["title", "abstract"], "limit": 1, "columns": ["app_doc_id"], "countries": ["JP"], "conditions": date_cond(*c["pat_years"]),
                        "group_conditions": [{"key": "fterms", "limit": 150}, {"key": "ipcs", "limit": 60}]})
    if status != 200: sys.exit(f"HTTP {status} {raw[:300].decode('utf8', 'replace')}")
    dr = json.loads(raw)["drilldowns_records"]; (ddir(slug) / "labels.json").write_text(json.dumps(dr, ensure_ascii=False))
    for key in ("fterms", "ipcs"):
        print("##", key)
        for k in dr[key][:80]: print(k["_key"], k["_nsubrecs"], (k.get("summary") or k.get("explain") or "")[:60], sep=" | ")

# ---------- 読み込みと集計 ----------
def norm_text(s): return unicodedata.normalize("NFKC", s or "").lower()

def make_nm(c):
    rules = [(re.compile(p), n) for p, n in c.get("norm", [])]; ja = c.get("ja", {})
    def nm(a):
        a = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", a)).strip().upper()
        for rx, n in rules:
            if rx.search(a): return n
        a = re.sub(r"[,.]", "", a)
        a = re.sub(r" (CO LTD|CORP|INC|LTD|LLC|KK|AG|GMBH|CO|LIMITED|CORPORATION|COMPANY)$", "", a).strip()
        return ja.get(a, a)
    return nm

def load_patents(slug, c):
    nm = make_nm(c); y0, y1 = c["pat_years"]; recs = {}
    for f in sorted(glob.glob(str(ddir(slug) / "pf" / "*.json"))):
        for r in json.load(open(f)).get("records", []): recs.setdefault(r["app_doc_id"], r)
    out = []
    for r in recs.values():
        y = int((r.get("earliest_app_date") or r.get("app_date") or "0")[:4] or 0)
        if not (y0 <= y <= y1): continue
        office = "WO" if r["app_doc_id"].endswith("W") or r.get("country") == "IB" else r.get("country") or "?"   # 番号末尾 W は PCT 国際出願
        apps = [a for a in (r.get("docdb_applicants") or []) if a.strip()] or [a for a in (r.get("apm_applicants") or []) if a.strip()]
        en = r.get("en_title") or ""
        out.append({"id": r["app_doc_id"], "pub": r.get("pub_id"), "office": office, "year": y, "fam": r.get("family_id") or r["app_doc_id"],
                    "app": sorted({nm(a) for a in apps}), "raw": sorted({(nm(a), re.sub(r"\s+", " ", unicodedata.normalize("NFKC", a)).strip().upper()) for a in apps}), "ipc": sorted({x[:4] for x in (r.get("ipcs") or [])}), "ipcg": sorted(set(r.get("ipcs") or [])),
                    "ft": sorted(set(r.get("fterms") or [])), "cit": r.get("citing_count") or 0,
                    "title": en.split("$@@@$")[0] if "$@@@$" in en else (r.get("title") or ""),     # en_title は「英訳$@@@$原文」の形式
                    "text": norm_text(" ".join(str(r.get(k) or "") for k in ("title", "abstract", "en_title", "en_abstract")))})
    return apply_exclude(out, c)

def apply_exclude(recs, c):
    """config の exclude に従い、strip の語を取り除くと keep のどれにも当たらないファミリーを外す。strip の語を含まないファミリーは対象外。"""
    ex = c.get("exclude")
    if not ex: return recs
    st, kp = re.compile(ex["strip"]), re.compile(ex["keep"]); txt = collections.defaultdict(str)
    for r in recs: txt[r["fam"]] += " " + r["text"]
    drop = {f for f, t in txt.items() if st.search(t) and not kp.search(st.sub("@", t))}
    c["_excluded"] = {"fam": len(drop), "pub": sum(1 for r in recs if r["fam"] in drop), "ids": drop}
    return [r for r in recs if r["fam"] not in drop]

def families(recs):
    """ファミリー単位に集約する。本文は同一ファミリーの全出願を連結し、どれかの言語で当たれば当たりとする。"""
    fam = collections.defaultdict(list)
    for r in recs: fam[r["fam"]].append(r)
    out = []
    for fid, rs in fam.items():
        rs.sort(key=lambda r: (r["year"], r["id"]))
        out.append({"fam": fid, "year": rs[0]["year"], "app": sorted({a for r in rs for a in r["app"]}), "ipc": sorted({x for r in rs for x in r["ipc"]}),
                    "ipcg": sorted({x for r in rs for x in r["ipcg"]}), "cit": max(r["cit"] for r in rs), "text": " ".join(r["text"] for r in rs), "n": len(rs), "members": rs})
    return out

def tag(rs, RX):
    """辞書の各項目に当たるかを 1 回だけ判定し、当たった項目名の集合を hit に持たせる。以後の集計はこれを数える。"""
    with multiprocessing.Pool(min(4, os.cpu_count() or 1), _tag_init, ({k: rx.pattern for k, rx in RX.items()},)) as p:
        for r, h in zip(rs, p.imap(_tag_one, (r["text"] for r in rs), chunksize=200)): r["hit"] = h

def _tag_init(pats):
    global _RX; _RX = {k: re.compile(v) for k, v in pats.items()}
def _tag_one(t): return {k for k, rx in _RX.items() if rx.search(t)}

def rate(rs, k): return round(100 * sum(1 for r in rs if k in r["hit"]) / max(1, len(rs)), 1)

def network(rs, RX, cat_of, cats, minc, skip=("用途",)):
    hit = {k: {i for i, r in enumerate(rs) if k in r["hit"]} for k in RX}
    n = len(rs); keep = [k for k in hit if len(hit[k]) >= minc and cat_of[k] not in skip]; cand = collections.defaultdict(list)
    for a, b in itertools.combinations(keep, 2):
        co = len(hit[a] & hit[b])
        if co < 5: continue
        lift = co * n / (len(hit[a]) * len(hit[b]))
        if lift >= 1.25: cand[a].append((lift, b, co)); cand[b].append((lift, a, co))
    links = set()
    for a in cand:
        for lift, b, co in sorted(cand[a], reverse=True)[:3]: links.add((min(a, b), max(a, b), round(lift, 2), co))
    used = {x for l in links for x in l[:2]}
    return {"nodes": [{"name": k, "value": len(hit[k]), "category": cats.index(cat_of[k]), "symbolSize": round(8 + 34 * math.sqrt(len(hit[k]) / n), 1)} for k in keep if k in used],
            "links": [{"source": a, "target": b, "value": v, "count": co} for a, b, v, co in sorted(links)]}

def cmd_analyze(slug):
    c = cfg(slug); recs = load_patents(slug, c); fams = families(recs)
    Y0, Y1 = c["pat_years"]; years = list(range(Y0, Y1 + 1)); PY = list(range(c["paper_years"][0], c["paper_years"][1] + 1)); SPLIT = c["split"]; si = SPLIT - PY[0]
    cats = list(c["dict"]); cat_of = {k: g for g in cats for k in c["dict"][g]}; RX = {k: re.compile(v) for g in cats for k, v in c["dict"][g].items()}
    tag(recs, RX); tag(fams, RX)
    sc = tdir(slug) / "scite"; pop, items, den, aff, jr = (json.load(open(sc / f"{n}.json")) for n in ("population", "items", "denominator", "affiliation", "journal"))
    D = {"years": years, "cats": cats}

    oc = collections.Counter(r["office"] for r in recs)
    D["kpi"] = {"pub": len(recs), "fam": len(fams), "paper": pop["total_papers"], "paper_cit": pop["citations"],
                "top_office": OFFICE_JA.get(oc.most_common(1)[0][0]), "top_office_pct": round(100 * oc.most_common(1)[0][1] / len(recs))}
    fy = collections.Counter(f["year"] for f in fams)
    D["trend"] = {"years": PY, "paper": [pop["year"][str(y)][0] for y in PY], "patent": [fy.get(y, 0) if y <= Y1 else None for y in PY]}
    top_off = [o for o, _ in oc.most_common(6)]
    D["officeShare"] = [{"name": OFFICE_JA.get(o, o), "value": n} for o, n in oc.most_common(6)] + [{"name": "その他", "value": sum(n for o, n in oc.items() if o not in top_off)}]
    D["office"] = {"years": years, "series": [{"name": OFFICE_JA.get(o, o), "data": [sum(1 for r in recs if r["office"] == o and r["year"] == y) for y in years]} for o in top_off]}

    ac = collections.Counter(a for f in fams for a in f["app"]); top12 = [a for a, _ in ac.most_common(12)]
    D["appAll"] = [[a, n] for a, n in ac.most_common(25)]
    D["appOffice"] = {OFFICE_JA.get(o, o): [[a, n] for a, n in collections.Counter(a for r in recs if r["office"] == o for a in r["app"]).most_common(8)] for o in top_off[:5]}
    D["appYear"] = {"years": years, "apps": top12, "data": [[i, j, sum(1 for f in fams if a in f["app"] and f["year"] == y)] for j, a in enumerate(top12) for i, y in enumerate(years)]}
    D["appLate"] = [[a, n, round(100 * sum(1 for f in fams if a in f["app"] and f["year"] >= SPLIT) / n)] for a, n in ac.most_common(25)]
    rc3 = collections.Counter(a for f in fams if f["year"] >= Y1 - 2 for a in f["app"])
    D["appRising"] = sorted([[a, ac[a], n, round(100 * n / ac[a])] for a, n in rc3.items() if n >= 25 and ac[a] >= 40], key=lambda r: -r[3])[:15]

    # 名寄せの対応表：採用名ごとに、元の表記とファミリー数を並べる
    var = collections.defaultdict(collections.Counter)
    for f in fams:
        for n, a in {x for m in f["members"] for x in m["raw"]}: var[n][a] += 1
    basis = c.get("norm_basis", {})
    D["names"] = [[a, n, len(var[a]), basis.get(a) or ("表記の違いのみ" if len(var[a]) > 1 else "単一表記"), var[a].most_common()] for a, n in ac.most_common(50)]
    D["nameStat"] = {"raw": sum(len(v) for v in var.values()), "names": len(var), "none": sum(1 for f in fams if not f["app"])}
    # 調査範囲：除外件数と、subset の語を含むファミリーだけの年次推移
    if c.get("subset"):
        sx = re.compile(c["subset"]["pattern"]); sub = [f for f in fams if sx.search(f["text"])]; sy = collections.Counter(f["year"] for f in sub)
        sa = collections.Counter(a for f in sub for a in f["app"])
        D["scope"] = {"label": c["subset"]["label"], "fam": len(sub), "pct": round(100 * len(sub) / len(fams), 1), "year": [sy.get(y, 0) for y in years], "all": [fy.get(y, 0) for y in years],
                      "top": sa.most_common(12), "exFam": c.get("_excluded", {}).get("fam", 0), "exPub": c.get("_excluded", {}).get("pub", 0)}
    D["precision"] = [[k, cat_of[k], sum(1 for f in fams if k in f["hit"]), *c["precision"]["items"][k]] for k in RX if k in c.get("precision", {}).get("items", {})]

    igc = collections.Counter(x for f in fams for x in f["ipcg"])
    D["ipcg"] = [[k, v, round(100 * v / len(fams), 1)] for k, v in igc.most_common(14)]
    jp = [r for r in recs if r["office"] == "JP" and r["ft"]]; fc = collections.Counter(x for r in jp for x in r["ft"])
    D["fterm"] = {"n": len(jp), "top": [[k, v, round(100 * v / max(1, len(jp)), 1)] for k, v in fc.most_common(150)]}
    D["ftermRows"] = [[k + "（" + g + "）", l, fc[k], round(100 * fc[k] / max(1, len(jp)), 1)] for k, g, l in c.get("fterm_rows", []) if fc.get(k)]

    early = [f for f in fams if f["year"] < SPLIT]; late = [f for f in fams if f["year"] >= SPLIT]
    D["recentPatBase"] = round(100 * sum(1 for f in fams if f["year"] >= Y1 - 2) / len(fams), 1)
    pden = den["total"]; D["recentPapBase"] = round(100 * sum(den["year"][-3:]) / pden, 1)
    rows = []; D["cmp"] = {g: [] for g in cats}
    for k in RX:
        hit = [f for f in fams if k in f["hit"]]
        row = {"name": k, "cat": cat_of[k], "n": len(hit), "rate": round(100 * len(hit) / len(fams), 1), "early": rate(early, k), "late": rate(late, k),
               "recent": round(100 * sum(1 for f in hit if f["year"] >= Y1 - 2) / max(1, len(hit)), 1)}
        if k in items:
            it = items[k]
            row.update({"p_n": it["total"], "p_rate": round(100 * it["total"] / pden, 1), "p_early": round(100 * sum(it["year"][:si]) / sum(den["year"][:si]), 1),
                        "p_late": round(100 * sum(it["year"][si:]) / sum(den["year"][si:]), 1), "p_recent": round(100 * sum(it["year"][-3:]) / it["total"], 1), "p_cit": it["mean"],
                        "p_sup": it["supporting"], "p_con": it["contrasting"], "p_contrast": round(100 * it["contrasting"] / max(1, it["supporting"] + it["contrasting"]), 1)})
            D["cmp"][cat_of[k]].append([k, row["rate"], row["p_rate"]])
        rows.append(row)
    D["items"] = rows
    heat_items = [r["name"] for r in rows if r["cat"] != "用途"]
    offs = [o for o in ["JP", "CN", "US", "KR", "EP", "WO"] if oc.get(o, 0) >= 200]
    D["heatOffice"] = {"x": [OFFICE_JA[o] for o in offs], "y": heat_items, "n": [oc[o] for o in offs],
                       "data": [[i, j, rate([r for r in recs if r["office"] == o], k)] for i, o in enumerate(offs) for j, k in enumerate(heat_items)]}
    D["heatApp"] = {"x": top12, "y": heat_items, "n": [ac[a] for a in top12],
                    "data": [[i, j, rate([f for f in fams if a in f["app"]], k)] for i, a in enumerate(top12) for j, k in enumerate(heat_items)]}
    D["netPatent"] = network(fams, RX, cat_of, cats, round(len(fams) * 0.02))
    D["topCited"] = [[f["members"][0]["pub"] or f["members"][0]["id"], next((m["title"] for m in f["members"] if m["title"] and m["title"].isascii()), f["members"][0]["title"])[:110],
                      "、".join(f["app"][:2]), f["year"], f["cit"], f["n"]] for f in sorted(fams, key=lambda f: -f["cit"])[:15]]

    D["paper"] = {"total": pop["total_papers"], "abs": pden, "absMean": den["mean"], "citations": pop["citations"], "supporting": pop["supporting"], "contrasting": pop["contrasting"],
                  "mentioning": pop["mentioning"], "mean": pop["per_paper"]["mean"], "median": pop["per_paper"]["median"], "h": pop["h_index"], "uncited": pop["uncited_rate"],
                  "c100": pop["cited_100_plus"], "growth": pop["overview"]["annual_growth_rate_pct"], "top": pop["top_papers"], "recentTop": pop.get("recent_top", []),
                  "year": [[y] + pop["year"][str(y)] for y in PY], "cpp": [round(pop["year"][str(y)][1] / pop["year"][str(y)][0], 1) for y in PY]}
    D["inst"] = aff[:25]; skip = set(c.get("affiliation_skip", [])); cc = collections.Counter(); cw = collections.Counter()
    for name, country, n, cit, *_ in aff:        # 国別は、上位機関を所在国で合計したもの（上部組織と重なる機関は除く）
        if name not in skip: cc[country] += n; cw[country] += cit
    D["instCountry"] = [[k, n, round(cw[k] / n, 1)] for k, n in cc.most_common()]
    D["journal"] = jr
    json.dump(D, open(ddir(slug) / "result.json", "w"), ensure_ascii=False)

    P = lambda *a: print(*a, sep=" | ")
    P("KPI", D["kpi"]); P("TREND fam", D["trend"]["patent"]); P("TREND paper", D["trend"]["paper"])
    P("OFFICE", [(d["name"], d["value"], round(100 * d["value"] / len(recs), 1)) for d in D["officeShare"]])
    for s in D["office"]["series"]: P("OFFY", s["name"], s["data"])
    P("APPALL", D["appAll"]); P("APPLATE", D["appLate"]); P("APPRISING", D["appRising"])
    for o, r in D["appOffice"].items(): P("APPOFF", o, r)
    P("SCOPE", D.get("scope")); P("NAMESTAT", D["nameStat"])
    P("IPC", D["ipcg"]); P("FTERM n", D["fterm"]["n"], D["ftermRows"]); P("BASE patent recent3", D["recentPatBase"], "paper recent3", D["recentPapBase"])
    for r in rows: P("ITEM", r["name"], "n", r["n"], "rate", r["rate"], "early/late", r["early"], r["late"], "recent", r["recent"],
                     "PAPER rate/early/late/recent/cit/contrast", r.get("p_rate"), r.get("p_early"), r.get("p_late"), r.get("p_recent"), r.get("p_cit"), r.get("p_contrast"))
    for name, h in (("HEATOFF", D["heatOffice"]), ("HEATAPP", D["heatApp"])):
        for i, x in enumerate(h["x"]): P(name, x, h["n"][i], sorted([(h["y"][j], v) for ii, j, v in h["data"] if ii == i], key=lambda t: -t[1])[:7])
    P("NET", [(l["source"], l["target"], l["value"]) for l in sorted(D["netPatent"]["links"], key=lambda l: -l["value"])[:16]])
    P("TOPCITED", D["topCited"]); P("INSTCOUNTRY", D["instCountry"])

def cmd_inspect(slug, k=1):
    c = cfg(slug); recs = load_patents(slug, c)
    for g in c["dict"]:
        for name, pat in c["dict"][g].items():
            rx = re.compile(pat); print("##", name)
            for off in ("JP", "CN", "KR", "US"):
                rs = [r for r in recs if r["office"] == off]; hits = [(r, rx.search(r["text"])) for r in rs]; hits = [(r, m) for r, m in hits if m]
                for r, m in [h for h in hits if hash(h[0]["id"]) % 7 == 0][:int(k)]:
                    print("   ", off, "…" + r["text"][max(0, m.start() - 30):m.end() + 30].replace("\n", " ") + "…")
                print("  ", off, f"{len(hits)}/{len(rs)} = {100 * len(hits) / max(1, len(rs)):.1f}%")

def cmd_build(slug):
    c = cfg(slug); D = json.load(open(ddir(slug) / "result.json")); T = c["text"]; D["text"] = T; D["made"] = c.get("made", time.strftime("%Y年%m月"))
    (y0, y1), (p0, p1), s = c["pat_years"], c["paper_years"], c["split"]
    rep = {"__TITLE__": c["title"], "__PE__": f"{y0}〜{s - 1}年", "__PL__": f"{s}〜{y1}年", "__SL__": f"{s}〜{p1}年", "__PR3__": f"{y1 - 2}〜{y1}年", "__SR3__": f"{p1 - 2}〜{p1}年",
           "__PALL__": f"{y0}〜{y1}年", "__SALL__": f"{p0}〜{p1}年", "__PY1__": str(y1), "__SR0__": str(c.get("paper_recent_from", p1 - 2)),
           "__DATA__": json.dumps(D, ensure_ascii=False), "__ECHARTS__": open(ROOT / "skill/ip-landscape-report/scripts/vendor/echarts.min.js").read()}
    h = open(HERE / "report_template.html").read()
    for k, v in rep.items(): h = h.replace(k, v)
    out = ROOT / "docs" / c.get("out_slug", slug); out.mkdir(parents=True, exist_ok=True); (out / "index.html").write_text(h)
    if D.get("names"):
        with open(out / "applicant_names.csv", "w", encoding="utf-8-sig", newline="") as fp:
            w = csv.writer(fp); w.writerow(["出願人（採用名）", "ファミリー数", "統合の内容", "元の表記", "表記ごとのファミリー数"])
            for name, n, _, b, vs in D["names"]: w.writerows([name, n, b, v, k] for v, k in vs)
    print("built", out / "index.html", len(h))

if __name__ == "__main__":
    cmd, a = sys.argv[1], sys.argv[2:]
    {"fetch": cmd_fetch, "labels": cmd_labels, "inspect": cmd_inspect, "analyze": cmd_analyze, "build": cmd_build}[cmd](*a)
