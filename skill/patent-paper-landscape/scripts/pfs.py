"""Patentfield API（特許）と Scite MCP（論文・引用）から技術動向レポートを作る。標準ライブラリのみで動く。

作業フォルダ（themes/・data/・docs/ を置く場所）で実行する。別の場所なら環境変数 IPL_ROOT で指定する。

  準備     init    <slug> "テーマ名"        設定の雛形を作る
  取得     probe   <slug>                   検索式ごとの件数と例を見る（1言語1リクエスト）。取得に必要なリクエスト数も出す
           fetch   <slug>                   特許を取得する（取得済みは飛ばす）
           labels  <slug>                   Fターム・IPC の上位と分類名称（1リクエスト）
           scite   <slug>                   Scite MCP で行う呼び出しの一覧を出し、転記済みファイルを検査する
  整備     terms   <slug> [k]               頻出語（辞書の材料）
           names   <slug>                   名寄せの確認。上位出願人の元の表記と、同一の疑いがある組
           inspect <slug> [k]               辞書の各項目の出願先別ヒット率とヒット例
           sample  <slug> <項目名|all|population|excluded> [n]   精度を測るための無作為標本
  作成     analyze <slug>                   集計して result.json を書き、本文に使う数値を表示
           check   <slug>                   設定・転記・本文の数値を検査
           build   <slug>                   docs/<out_slug>/index.html を生成
           pdf     <slug>                   docs/<out_slug>/report.pdf を生成（Chrome を使う）
           index                            docs/index.html（一覧）を更新
  公開前   scan                             認証情報・個人のパス・生データの混入を検査

Patentfield のトークンは、トークンだけを書いたファイルのパスを PF_TOKEN_FILE で渡す（または PF_TOKEN）。
"""
import collections, csv, glob, html, itertools, json, math, multiprocessing, os, pathlib, random, re, shutil, subprocess, sys, time, unicodedata, urllib.error, urllib.request, zlib

HERE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(os.environ.get("IPL_ROOT", os.getcwd())).resolve()
API = "https://api.patentfield.com/api/v1/patents/search"
COLS = ["app_doc_id", "pub_id", "country", "app_date", "earliest_app_date", "family_id", "title", "abstract", "en_title", "en_abstract",
        "docdb_applicants", "apm_applicants", "ipcs", "fterms", "citing_count"]
OFFICE_JA = {"JP": "日本", "CN": "中国", "US": "米国", "KR": "韓国", "EP": "欧州特許庁", "WO": "PCT国際出願", "TW": "台湾", "DE": "ドイツ", "IN": "インド",
             "CA": "カナダ", "AU": "オーストラリア", "FR": "フランス", "GB": "英国"}

def tdir(slug): return ROOT / "themes" / slug
def cfg(slug):
    """テーマの設定を読み、共通の名寄せ規則（references/applicants.json）を後ろに足す。テーマ側の規則が優先される。"""
    p = tdir(slug) / "config.json"
    if not p.exists(): sys.exit(f"{p} がありません。作業フォルダで実行しているか確認するか、init で作ってください")
    c = json.load(open(p)); sh = json.load(open(HERE.parent / "references" / "applicants.json"))
    c["norm"] = c.get("norm", []) + sh["norm"]; c["ja"] = {**sh["ja"], **c.get("ja", {})}; c["norm_basis"] = {**sh["norm_basis"], **c.get("norm_basis", {})}
    return c
def ddir(slug):
    p = ROOT / "data" / "pf_scite" / slug; (p / "pf").mkdir(parents=True, exist_ok=True); return p

# ---------- Patentfield API ----------
def token():
    t = os.environ.get("PF_TOKEN") or (pathlib.Path(os.environ["PF_TOKEN_FILE"]).read_text().strip() if os.environ.get("PF_TOKEN_FILE") else "")
    if not t: sys.exit("PF_TOKEN または PF_TOKEN_FILE を設定してください")
    return t

def call(body, interval=float(os.environ.get("PF_INTERVAL", 16)), retry=3):
    """1 リクエスト送る。レート上限（4 回/分）に合わせて間隔を空ける。前回の時刻はファイルに残し、別のコマンドを続けて実行しても間隔を保つ。"""
    stamp = ROOT / "data" / "pf_scite" / ".last_call"; stamp.parent.mkdir(parents=True, exist_ok=True)
    wait = interval - (time.time() - (stamp.stat().st_mtime if stamp.exists() else 0))
    if wait > 0: time.sleep(min(wait, interval))
    req = urllib.request.Request(API, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Token {token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r: status, raw = r.status, r.read()
    except urllib.error.HTTPError as e: status, raw = e.code, e.read()
    stamp.touch()
    if status != 200 and b"over by minute" in raw and retry:
        print("1分あたりの上限に達したため、60秒待って再送する", flush=True); time.sleep(60); return call(body, interval, retry - 1)
    return status, raw

def date_cond(y0, y1):
    return [{"key": "earliest_app_date", "q": f"{y0}-01-01", "op": ">=", "lop": "and"}, {"key": "earliest_app_date", "q": f"{y1}-12-31", "op": "<=", "lop": "and"}]

def cmd_probe(slug):
    """検索式ごとに 1 リクエスト送り、件数・出願先・年別件数・名称の例を見る。検索式を直すたびに使ってよい。"""
    c = cfg(slug); y0, y1 = c["pat_years"]; plan = {}; total = 0
    for lang, q in c["queries"].items():
        status, raw = call({"q": q, "targets": ["title", "abstract"], "limit": 40, "columns": ["app_doc_id", "country", "title", "en_title"], "conditions": date_cond(y0, y1),
                            "group_conditions": [{"key": "earliest_app_year", "limit": 40}, {"key": "country", "limit": 12}]})
        if status == 404: print("##", lang, "0件。検索式を見直す"); plan[lang] = {"q": q, "years": {}}; continue
        if status != 200: sys.exit(f"ERROR {lang} HTTP {status} {raw[:300].decode('utf8', 'replace')}")
        d = json.loads(raw); g = d.get("drilldowns_records") or {}
        yr = {int(k["_key"]): k["_nsubrecs"] for k in g.get("earliest_app_year", []) if str(k["_key"]).isdigit()}
        plan[lang] = {"q": q, "years": {str(y): yr.get(y, 0) for y in range(y0, y1 + 1)}}
        n = sum(max(1, math.ceil(sum(yr.get(y, 0) for y in range(a, b + 1)) / 1000)) for a, b in chunks(plan[lang]["years"], y0, y1)); total += n
        print("##", lang, "件数", d.get("n_hits"), "取得に必要なリクエスト", n, "| 本日の使用回数", ((d.get("stats") or {}).get("total_request_count") or {}).get("in_day"))
        print("   年別", plan[lang]["years"]); print("   出願先", [(k["_key"], k["_nsubrecs"]) for k in g.get("country", [])])
        for r in d["records"][:12]: print("   -", r.get("country"), "|", (r.get("title") or "")[:60], "|", (r.get("en_title") or "").split("$@@@$")[0][:70])
    (ddir(slug) / "probe.json").write_text(json.dumps(plan, ensure_ascii=False)); print("fetch の見込み", total, "リクエスト（言語間の重複は取得後に除く）")

def chunks(years, y0, y1):
    """年別件数が分かっていれば、合計 1,000 件以内の連続した年をまとめてリクエスト数を減らす。"""
    if not years: return [(y, y) for y in range(y0, y1 + 1)]
    out = []; a = y0; acc = 0
    for y in range(y0, y1 + 1):
        n = int(years.get(str(y), 0))
        if y > a and acc + n > 1000: out.append((a, y - 1)); a, acc = y, 0
        acc += n
    return out + [(a, y1)]

def cmd_fetch(slug):
    c = cfg(slug); base = ddir(slug); out = base / "pf"; sent = 0; y0, y1 = c["pat_years"]
    pf = base / "plan.json"; plan = json.loads(pf.read_text()) if pf.exists() else {}
    probe = json.loads((base / "probe.json").read_text()) if (base / "probe.json").exists() else {}
    for lang, q in c["queries"].items():
        old = plan.get(lang); have = sorted(out.glob(f"{lang}_*.json"))
        if old and (old["q"] != q or old["span"] != [y0, y1]):          # 検索式や期間が変わったら、古い取得結果は退避して取り直す
            bk = base / f"pf_old_{time.strftime('%Y%m%d%H%M%S')}"; bk.mkdir(exist_ok=True)
            for f in have: shutil.move(str(f), bk / f.name)
            print(lang, "検索式または期間が変わったため、取得済みの", len(have), "ファイルを", bk.name, "へ移して取り直す"); old = None; have = []
        if not old:
            pr = probe.get(lang, {}); ch = chunks(pr.get("years") if pr.get("q") == q and not have else None, y0, y1)
            plan[lang] = old = {"q": q, "span": [y0, y1], "chunks": ch}; pf.write_text(json.dumps(plan, ensure_ascii=False))
        for a, b in old["chunks"]:
            page = 1
            while True:
                f = out / (f"{lang}_{a}_{page}.json" if a == b else f"{lang}_{a}-{b}_{page}.json")
                if f.exists(): d = json.loads(f.read_text())
                else:
                    status, raw = call({"q": q, "targets": ["title", "abstract"], "limit": 1000, "page": page, "columns": COLS, "sort_keys": ["app_date"], "conditions": date_cond(a, b)}); sent += 1
                    if status == 404: d = {"records": [], "n_hits": 0}
                    elif status != 200: sys.exit(f"ERROR {lang} {a}-{b} {page} HTTP {status} {raw[:300].decode('utf8', 'replace')}")
                    else: d = json.loads(raw)
                    f.write_text(json.dumps(d, ensure_ascii=False)); st = (d.get("stats") or {}).get("total_request_count", {})
                    print(lang, f"{a}-{b}", page, "n_hits", d.get("n_hits"), "got", len(d.get("records", [])), "requests today", st.get("in_day"), flush=True)
                if page * 1000 >= (d.get("n_hits") or 0) or not d.get("records"): break
                page += 1
    for f in out.glob("*.json"):                                         # 設定から消した言語の結果は集計に混ぜない
        if f.name.split("_")[0] not in c["queries"]: print("注意：config にない言語のファイル", f.name, "が残っている")
    print("done. requests sent:", sent)

def cmd_labels(slug):
    """Fターム・IPC の上位と分類名称を取得する。config の fterm_rows・ipc_label を書くときの材料。"""
    c = cfg(slug); q = c["queries"].get("ja") or next(iter(c["queries"].values()))
    status, raw = call({"q": q, "targets": ["title", "abstract"], "limit": 1, "columns": ["app_doc_id"], "countries": ["JP"], "conditions": date_cond(*c["pat_years"]),
                        "group_conditions": [{"key": "fterms", "limit": 150}, {"key": "ipcs", "limit": 60}]})
    if status == 404: sys.exit("日本出願が0件のため、Fターム・IPC の名称は取得できません")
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

def require_fn(rq):
    """require の判定関数。正規表現 1 本か、{"term": 固有語, "broad": 広い語, "with": 広い語と併せて必要な語, "not": あれば外す語} で書く。"""
    if isinstance(rq, str): rq = {"term": rq}
    rx = {k: re.compile(v) for k, v in rq.items() if v}; hit = lambda k, t: k in rx and rx[k].search(t)
    return lambda t: not hit("not", t) and bool(hit("term", t) or (hit("broad", t) and ("with" not in rx or hit("with", t))))

def apply_exclude(recs, c):
    """config に従って対象外のファミリーを外す。
    require：名称・要約がこの条件を満たさないファミリーを外す（検索のノイズ対策）。書き方は require_fn。
    exclude：strip の語を取り除くと keep のどれにも当たらないファミリーを外す（隣接技術だけの出願の除外）。strip の語を含まないファミリーは残す。"""
    ex, rq = c.get("exclude"), c.get("require")
    if not ex and not rq: return recs
    txt = collections.defaultdict(str)
    for r in recs: txt[r["fam"]] += " " + r["text"]
    drop = set()
    if rq: ok = require_fn(rq); drop |= {f for f, t in txt.items() if not ok(t)}
    if ex: st, kp = re.compile(ex["strip"]), re.compile(ex["keep"]); drop |= {f for f, t in txt.items() if st.search(t) and not kp.search(st.sub("@", t))}
    c["_excluded"] = {"fam": len(drop), "pub": sum(1 for r in recs if r["fam"] in drop), "recs": [r for r in recs if r["fam"] in drop]}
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
        if co < max(3, min(5, n // 200)): continue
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
    if not fams: sys.exit("特許データがありません。先に fetch を実行してください")
    bad = scite_problems(slug, c)
    if bad: sys.exit("Scite の転記に不備があります（scite コマンドで確認）\n  " + "\n  ".join(bad))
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
    rm = D["risingMin"] = [max(5, len(fams) // 300), max(3, len(fams) // 480)]; D["minQuad"] = max(10, len(fams) // 120)
    rc3 = collections.Counter(a for f in fams if f["year"] >= Y1 - 2 for a in f["app"])
    D["appRising"] = sorted([[a, ac[a], n, round(100 * n / ac[a])] for a, n in rc3.items() if n >= rm[1] and ac[a] >= rm[0]], key=lambda r: -r[3])[:15]

    # 名寄せの対応表：採用名ごとに、元の表記とファミリー数を並べる
    var = collections.defaultdict(collections.Counter)
    for f in fams:
        for n, a in {x for m in f["members"] for x in m["raw"]}: var[n][a] += 1
    basis = c.get("norm_basis", {})
    D["names"] = [[a, n, len(var[a]), basis.get(a) or ("表記の違いのみ" if len(var[a]) > 1 else "単一表記"), sorted(var[a].items(), key=lambda x: (-x[1], x[0]))] for a, n in ac.most_common(50)]
    D["nameStat"] = {"raw": sum(len(v) for v in var.values()), "names": len(var), "none": sum(1 for f in fams if not f["app"])}
    # 調査範囲：除外件数と、subset の語を含むファミリーだけの年次推移
    if c.get("subset"):
        sx = re.compile(c["subset"]["pattern"]); sub = [f for f in fams if sx.search(f["text"])]; sy = collections.Counter(f["year"] for f in sub)
        sa = collections.Counter(a for f in sub for a in f["app"])
        D["scope"] = {"label": c["subset"]["label"], "fam": len(sub), "pct": round(100 * len(sub) / len(fams), 1), "year": [sy.get(y, 0) for y in years], "all": [fy.get(y, 0) for y in years],
                      "top": sa.most_common(12), "exFam": c.get("_excluded", {}).get("fam", 0), "exPub": c.get("_excluded", {}).get("pub", 0)}
    D["precision"] = [[k, cat_of[k], sum(1 for f in fams if k in f["hit"]), *c["precision"]["items"][k]] for k in RX if k in c.get("precision", {}).get("items", {})]

    pi = c.get("precision", {}).get("items", {}); ok, m = sum(v[0] for v in pi.values()), sum(v[1] for v in pi.values())
    D["precisionAll"] = {"n": m, "ok": ok, "pct": round(100 * ok / m, 1) if m else None}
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
                        "p_sup": it["supporting"], "p_con": it["contrasting"], "p_contrast": round(100 * it["contrasting"] / (it["supporting"] + it["contrasting"]), 1) if it["supporting"] + it["contrasting"] >= 100 else None})
            D["cmp"][cat_of[k]].append([k, row["rate"], row["p_rate"]])
        rows.append(row)
    D["items"] = rows
    heat_items = [r["name"] for r in rows if r["cat"] != "用途"]
    offs = [o for o in ["JP", "CN", "US", "KR", "EP", "WO"] if oc.get(o, 0) >= max(30, len(fams) // 60)]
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
    P("SCOPE", D.get("scope")); P("EXCLUDED", c.get("_excluded", {}).get("fam", 0), c.get("_excluded", {}).get("pub", 0)); P("NAMESTAT", D["nameStat"]); P("PRECISION", D["precisionAll"], [(p[0], f"{p[3]}/{p[4]}") for p in D["precision"] if p[3] / p[4] < .9])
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
                for r, m in [h for h in hits if zlib.crc32(h[0]["id"].encode()) % 7 == 0][:int(k)]:
                    print("   ", off, "…" + r["text"][max(0, m.start() - 30):m.end() + 30].replace("\n", " ") + "…")
                print("  ", off, f"{len(hits)}/{len(rs)} = {100 * len(hits) / max(1, len(rs)):.1f}%")

def cmd_build(slug):
    c = cfg(slug); D = json.load(open(ddir(slug) / "result.json")); T = c["text"]; D["text"] = T; D["made"] = c.get("made") or time.strftime("%Y年%m月")
    out_slug = c.get("out_slug") or slug; D["reportUrl"] = c["base_url"].rstrip("/") + f"/{out_slug}/" if c.get("base_url") else ""
    (y0, y1), (p0, p1), s = c["pat_years"], c["paper_years"], c["split"]
    rep = {"__TITLE__": c["title"], "__PE__": f"{y0}〜{s - 1}年", "__PL__": f"{s}〜{y1}年", "__SL__": f"{s}〜{p1}年", "__PR3__": f"{y1 - 2}〜{y1}年", "__SR3__": f"{p1 - 2}〜{p1}年",
           "__PALL__": f"{y0}〜{y1}年", "__SALL__": f"{p0}〜{p1}年", "__PY1__": str(y1), "__SR0__": str(c.get("paper_recent_from", p1 - 2)),
           "__LANGS__": "・".join({"ja": "日本語", "en": "英語", "zh": "中国語", "ko": "韓国語"}.get(k, k) for k in ("ja", "en", "zh", "ko") if k in c["queries"]),
           "__DATA__": json.dumps(D, ensure_ascii=False).replace("</", "<\\/"), "__ECHARTS__": open(HERE / "vendor" / "echarts.min.js").read()}
    h = open(HERE / "report_template.html").read()
    for k, v in rep.items(): h = h.replace(k, v)
    out = ROOT / "docs" / out_slug; out.mkdir(parents=True, exist_ok=True); (out / "index.html").write_text(h)
    if D.get("names"):
        with open(out / "applicant_names.csv", "w", encoding="utf-8-sig", newline="") as fp:
            w = csv.writer(fp); w.writerow(["出願人（採用名）", "ファミリー数", "統合の内容", "元の表記", "表記ごとのファミリー数"])
            for name, n, _, b, vs in D["names"]: w.writerows([name, n, b, v, k] for v, k in vs)
    print("built", out / "index.html", len(h))

# ---------- 設定の雛形 ----------
TEXT_KEYS = {"srcline": "", "lead": "", "summary": "", "definition": "", "pat_cond": "", "paper_cond": "", "tools": [], "trend": [], "office": [], "players": [], "rising": "", "app_table": [],
             "ipc_label": {}, "ipc": "", "fterm": "", "patitems": [], "heatoff": [], "heatapp": [], "net": [], "cited": "", "inst": [], "journal": "", "top": "", "pitems": [], "cmp": "", "cmplist": [],
             "map": [], "conclusions": [], "use": [], "norm_policy": [], "precision": ""}
def cmd_init(slug, name):
    p = tdir(slug) / "config.json"
    if p.exists(): sys.exit(f"{p} は既にあります")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", slug): sys.exit("slug は英小文字・数字・アンダースコアで付けてください")
    y = time.localtime().tm_year; ex = json.load(open(HERE.parent / "references" / "example_text.json"))
    c = {"slug": slug, "out_slug": slug, "title": f"{name}に関する特許・論文調査分析", "made": time.strftime("%Y年%m月"), "index_title": name, "index_summary": "", "base_url": "",
         "pat_years": [y - 11, y - 2], "paper_years": [y - 11, y - 1], "split": y - 6, "paper_recent_from": y - 3, "queries": {"ja": "", "zh": "", "ko": "", "en": ""},
         "scite": {"population": {"title": "", "date_from": str(y - 11), "date_to": str(y - 1)}, "denominator_abstract": ""},
         "scite_items": {}, "dict": {"課題": {}, "用途": {}, "要素技術": {}}, "require": None, "exclude": None, "subset": None, "norm": [], "ja": {}, "norm_basis": {}, "affiliation_skip": [], "fterm_rows": [],
         "precision": {"population": {}, "items": {}}, "text": {**TEXT_KEYS, **ex}}
    (tdir(slug) / "scite").mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(c, ensure_ascii=False, indent=1)); print("作成", p)

# ---------- Scite MCP の転記 ----------
def scite_problems(slug, c):
    d = tdir(slug) / "scite"; out = []; ny = c["paper_years"][1] - c["paper_years"][0] + 1; J = {}
    for n in ("population", "affiliation", "journal", "denominator", "items"):
        try: J[n] = json.load(open(d / f"{n}.json"))
        except FileNotFoundError: out.append(f"{n}.json がない")
        except ValueError as e: out.append(f"{n}.json を読めない：{e}")
    p = J.get("population")
    if p:
        out += [f"population.json に {k} がない" for k in ("total_papers", "citations", "supporting", "contrasting", "mentioning", "per_paper", "overview", "h_index", "uncited_rate", "cited_100_plus", "year", "top_papers") if k not in p]
        miss = [y for y in range(c["paper_years"][0], c["paper_years"][1] + 1) if str(y) not in p.get("year", {})]
        if miss: out.append(f"population.json の year に {miss} がない（0件の年は [0, 0, 0, 0] と書く）")
        elif sum(v[0] for v in p["year"].values()) != p.get("total_papers"): out.append(f"population.json：年別の合計 {sum(v[0] for v in p['year'].values())} と total_papers {p.get('total_papers')} が違う")
    dn = J.get("denominator")
    if dn and (len(dn.get("year", [])) != ny or sum(dn["year"]) != dn.get("total")): out.append(f"denominator.json：year は{ny}年分で、合計が total と一致すること")
    names = {k for g in c["dict"].values() for k in g}
    for k, v in (J.get("items") or {}).items():
        if k not in names: out.append(f"items.json の「{k}」が辞書の項目名にない")
        if len(v.get("year", [])) != ny or sum(v["year"]) != v.get("total"): out.append(f"items.json「{k}」：year は{ny}年分で、合計が total と一致すること（今は{len(v.get('year', []))}年分、合計{sum(v.get('year', []))}、total {v.get('total')}）")
        miss = [x for x in ("citations", "supporting", "contrasting", "mean") if x not in v]
        if miss: out.append(f"items.json「{k}」に {miss} がない")
    for r in J.get("affiliation") or []:
        if len(r) != 7: out.append(f"affiliation.json の {r[:1]} は7項目にする"); break
    return out

def cmd_scite(slug):
    c = cfg(slug); d = tdir(slug) / "scite"; P = c["scite"]["population"]; ab = c["scite"]["denominator_abstract"]; have = lambda n: (d / f"{n}.json").exists()
    print("Scite MCP の bibliometrics を次の引数で呼び、結果を themes/%s/scite/ に転記する（形式は references/scite_mcp.md）。1行が1コール。\n" % slug)
    for n, a in (("population", {**P, "group_by": "year"}), ("population の recent_top", {**P, "date_from": str(c.get("paper_recent_from", c["paper_years"][1] - 2)), "group_by": "year"}),
                 ("affiliation", {**P, "group_by": "affiliation", "limit": 60}), ("journal", {**P, "group_by": "journal", "limit": 15}), ("denominator", {**P, "abstract": ab, "group_by": "year"})):
        print("済" if have(n.split(" ")[0]) else "未", n, json.dumps(a, ensure_ascii=False))
    done = json.load(open(d / "items.json")) if have("items") else {}
    for k, q in c.get("scite_items", {}).items(): print("済" if k in done and done[k].get("abstract") == q else "未", "items：" + k, json.dumps({**P, "abstract": q, "group_by": "year"}, ensure_ascii=False))
    print("\n転記の検査：", "不備なし" if not (b := scite_problems(slug, c)) else "\n  " + "\n  ".join(b))

# ---------- 整備（辞書・名寄せ・精度） ----------
STOP = set("the a an and or of in on for to with by is are be as at from that this which wherein said having has have between first second one more least method device comprising comprises including includes used using use present invention disclosure provided provides provide thereof same can may its it into than not such also each other when according relates relate based preparation manufacturing producing therefor particular particularly specifically invention's utility model discloses application field belongs technical following steps".split())
def cmd_terms(slug, k=40):
    """名称・要約の頻出語（ファミリーに占める割合）。辞書の項目と、日英中韓それぞれの語を決める材料。"""
    c = cfg(slug); recs = load_patents(slug, c); random.Random(7).shuffle(recs); k = int(k)
    def show(name, rs, f):
        rs = rs[:3000]; n = collections.Counter(t for r in rs for t in set(f(r["text"])) - boil)
        print(f"## {name}（{len(rs)}件）"); print("  " + "、".join(f"{t} {100 * v / len(rs):.0f}%" for t, v in n.most_common(k)))
    def en(m):
        def f(t):
            w = re.findall(r"[a-z][a-z0-9-]+|[.,;:()]", t)
            for i in range(len(w) - m + 1):
                g = w[i:i + m]
                if not any(x in STOP or len(x) < 2 for x in g): yield " ".join(g)
        return f
    boil = set("選択図 解決手段 本発明 実施形態 本開示 本明細書 製造方法 本申请 实施例 상기 포함하는 있다 포함한다 복수의 이를 또는 적어도 발명은 관한 의해 서로".split())
    zs = re.compile(r"(?:所述|包括|本发明|公开|提供|具有|涉及|实用新型|技术领域)|[的和及与或在为是对将从由其该所之以中于有并且一种]")
    show("英語 1語", recs, en(1)); show("英語 2語", recs, en(2)); show("英語 3語", recs, en(3))
    show("日本語（漢字・カタカナの連続）", [r for r in recs if r["office"] == "JP"], lambda t: [x for x in re.findall(r"[ァ-ヶー一-龥]{3,14}", t)])
    show("中国語", [r for r in recs if r["office"] == "CN"], lambda t: [x for y in re.findall(r"[一-龥]{2,}", t) for x in zs.split(y) if 2 <= len(x) <= 8])
    show("韓国語", [r for r in recs if r["office"] == "KR"], lambda t: [x for x in re.findall(r"[가-힣]{2,}", t)])

GEN = set("CO LTD LIMITED INC CORP CORPORATION COMPANY LLC KK AG GMBH SA SAS NV BV THE OF AND & FOR IN GROUP HOLDINGS HOLDING TECH TECHNOLOGY TECHNOLOGIES SCIENCE SCI RES RESEARCH INST INSTITUTE UNIV UNIVERSITY NEW ENERGY MATERIAL MATERIALS IND INDUSTRY INDUSTRIAL DEV DEVELOPMENT INTERNATIONAL INT ELECTRIC ELECTRONICS ELECTRONIC POWER BATTERY SYSTEMS SYSTEM CHINA JAPAN KOREA USA AMERICA EUROPE BEIJING SHANGHAI SHENZHEN GUANGDONG JIANGSU ZHEJIANG SUZHOU GUANGZHOU HANGZHOU NANJING WUHAN HEFEI TIANJIN CHENGDU SICHUAN HUNAN HUBEI ANHUI SHANDONG CHONGQING NINGBO WUXI CHANGZHOU DONGGUAN HUIZHOU JIANGXI FUJIAN HENAN XIAN NAT NATIONAL STATE CENTER CENTRE ACADEMY INTELLIGENT EQUIPMENT ADVANCED FOUNDATION COOP".split())
def cmd_names(slug):
    """名寄せの確認。統合しすぎ（上位の元の表記）と統合漏れ（同一の疑いがある組）の両方を見る。"""
    c = cfg(slug); fams = families(load_patents(slug, c)); var = collections.defaultdict(collections.Counter); ac = collections.Counter(a for f in fams for a in f["app"])
    for f in fams:
        for n, a in {x for m in f["members"] for x in m["raw"]}: var[n][a] += 1
    print(f"## 上位50出願人と元の表記（統合しすぎていないか）　表記 {sum(map(len, var.values()))} → 出願人 {len(var)}")
    for a, n in ac.most_common(50): print(f"  {a} {n}：" + "、".join(f"{v}({m})" for v, m in var[a].most_common(8)) + ("" if len(var[a]) <= 8 else f" ほか{len(var[a]) - 8}"))
    tok = {a: {t for t in re.findall(r"[A-Z][A-Z0-9]{2,}", a) if t not in GEN} for a in ac}; own = collections.defaultdict(set)
    for a, ts in tok.items():
        for t in ts: own[t].add(a)
    top = max(3, len(fams) // 1500); seen = set(); print(f"\n## 統合漏れの疑い 1：固有の語が共通する（どちらかが{top}件以上）")
    for t, s in sorted(own.items(), key=lambda x: -max(ac[a] for a in x[1])):
        s = tuple(sorted(s, key=lambda a: -ac[a]))
        if 2 <= len(s) <= 6 and ac[s[0]] >= top and s not in seen: seen.add(s); print(f"  [{t}] " + " ／ ".join(f"{a}({ac[a]})" for a in s))
    print("\n## 統合漏れの疑い 2：同じファミリーに必ず一緒に現れる（日本語表記と英語表記の可能性。共同出願のこともある）")
    co = collections.Counter((a, b) for f in fams for a in f["app"] for b in f["app"] if a != b)
    for (a, b), n in sorted(co.items(), key=lambda x: -x[1]):
        if not a.isascii() and re.search(r"[ァ-ヶ]{3}|株式会社|公司|大学法人", a) and n >= 2 and n >= .8 * ac[a]: print(f"  {a}({ac[a]}) → {b}({ac[b]}) 同時 {n}")

def cmd_sample(slug, what, n=30, seed=33):
    """精度を測るための標本。前後の文を読み、項目の意味で使われているものを数えて config の precision に [適切, 確認数] で書く。"""
    c = cfg(slug); recs = load_patents(slug, c); fams = families(recs); n = int(n); D = {k: v for g in c["dict"].values() for k, v in g.items()}
    if what in ("population", "excluded"):
        fs = fams if what == "population" else families(c.get("_excluded", {}).get("recs", []))
        for i, f in enumerate(random.Random(int(seed)).sample(fs, min(n, len(fs))), 1): m = f["members"][0]; print(f"{i}. {m['id']} | {m['title'][:90]} | {f['text'][:260]}")
        return print(f"母数 {len(fs)}ファミリー")
    if what != "all" and what not in D: sys.exit("項目名が辞書にありません：" + "、".join(D))
    for k in (D if what == "all" else [what]):
        rx = re.compile(D[k]); fs = [(f, m) for f in fams if (m := rx.search(f["text"]))]; print(f"\n## {k}（{len(fs)}ファミリー）")
        for i, (f, m) in enumerate(random.Random(int(seed)).sample(fs, min(n, len(fs))), 1):
            t = f["text"]; print(f"{i}. {f['fam']} …{t[max(0, m.start() - 60):m.start()]}【{m.group()}】{t[m.end():m.end() + 60]}…")

# ---------- 検査 ----------
def cmd_check(slug):
    c = cfg(slug); T = c["text"]; err, warn = [], []; items = {k: v for g in c["dict"].values() for k, v in g.items()}
    for k, v in items.items():
        try:
            if re.compile(v).search(""): err.append(f"辞書「{k}」が空文字に当たる（| の重複など）")
            if re.search(r"[A-Z]", re.sub(r"\\.", "", v)): warn.append(f"辞書「{k}」に大文字がある（本文は小文字化済みなので当たらない）")
        except re.error as e: err.append(f"辞書「{k}」の正規表現が不正：{e}")
    for p, _ in c["norm"]:
        try: re.compile(p)
        except re.error as e: err.append(f"norm「{p}」が不正：{e}")
    err += scite_problems(slug, c)
    err += [f"text.{k} が空" for k in TEXT_KEYS if not T.get(k) and not (k == "fterm" and not c.get("fterm_rows"))]
    if re.search(r"TODO|〇〇|◯◯", json.dumps(T, ensure_ascii=False)): err.append("本文に書きかけの印（TODO・〇〇）が残っている")
    P = c.get("precision", {}).get("items", {}); rest = [k for k in items if k not in P]
    if rest: err.append("精度を測っていない項目：" + "、".join(rest))
    warn += [f"適合率が低い：{k} {a}/{b}。辞書を直すか、数値の扱いを弱める" for k, (a, b) in P.items() if a / b < .85]
    rp = ddir(slug) / "result.json"
    if not rp.exists(): err.append("result.json がない（analyze を実行する）")
    else:
        D = json.load(open(rp)); nums = set()
        if rp.stat().st_mtime < (tdir(slug) / "config.json").stat().st_mtime: warn.append("config.json が result.json より新しい。辞書・名寄せ・精度を直したなら analyze をやり直す")
        def walk(x):
            if isinstance(x, dict): [walk(v) for v in x.values()]
            elif isinstance(x, list): [walk(v) for v in x]
            elif isinstance(x, (int, float)) and not isinstance(x, bool): nums.update((round(float(x), 2), round(float(x), 1), float(round(x))))
        walk(D); walk([100 * d["value"] / D["kpi"]["pub"] for d in D["officeShare"]]); R = {r["name"]: r for r in D["items"]}; hp = {(D["heatApp"]["x"][i], D["heatApp"]["y"][j]): v for i, j, v in D["heatApp"]["data"]}; pairs = 0
        for k, v in T.items():
            if k in ("ipc_label", "tools", "use", "map_note"): continue
            for t in ([v] if isinstance(v, str) else [" ".join(map(str, x)) if isinstance(x, list) else x for x in v]):
                t = re.sub(r"<[^>]+>", "", t); s = re.sub(r"[A-H]\d\d[A-Z][\d/]*|\d[A-Z]\d{3}[A-Z]{2}\d+", lambda m: " " * len(m.group()), t)
                for m in re.finditer(r"\d[\d,]*(\.\d+)?", s):
                    q = float(m.group().rstrip(",").replace(",", ""))
                    if q not in nums and not 1990 <= q <= 2050: warn.append(f"集計結果にない数値 {m.group()}（{k}：…{t[max(0, m.start() - 14):m.end() + 8]}…）。計算で出した値なら検算する")
                for nm, a, b in re.findall(r"([^、。（）>：]+)（([\d.]+)%→([\d.]+)%）", t):
                    if (r := R.get(nm.strip())):
                        pairs += 1
                        if (float(a), float(b)) not in ((r["early"], r["late"]), (r.get("p_early"), r.get("p_late"))): err.append(f"{k}：{nm.strip()} {a}→{b} は集計（特許 {r['early']}→{r['late']}、論文 {r.get('p_early')}→{r.get('p_late')}）と違う")
        for a, t in T.get("app_table", []):
            if a not in D["heatApp"]["x"]: warn.append(f"app_table の「{a}」が上位12出願人にない"); continue
            for y in D["heatApp"]["y"]:
                for v in re.findall(re.escape(y) + r"（(\d+)%", t):
                    pairs += 1
                    if abs(hp[(a, y)] - int(v)) > .51: err.append(f"app_table {a}：{y} {v}% は集計 {hp[(a, y)]}% と違う")
        print("項目名と数値の組を照合：", pairs, "組")
    for w in warn: print("注意", w)
    for e in err: print("不備", e)
    print(f"不備 {len(err)}件、注意 {len(warn)}件"); sys.exit(1 if err else 0)

def cmd_scan():
    """公開前の検査。Git の対象になるファイルに、認証情報・個人のパス・生データ・IPL_BAN（| 区切りの語）が含まれないか調べる。PDF は圧縮を解いて見る。"""
    fs = [f for f in subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0") if f and (ROOT / f).is_file()]
    tk = os.environ.get("PF_TOKEN") or (pathlib.Path(os.environ["PF_TOKEN_FILE"]).read_text().strip() if os.environ.get("PF_TOKEN_FILE") else "")
    if not tk: sys.exit("トークンの混入を調べるため、PF_TOKEN_FILE を設定してください")
    words = {"トークン": tk.encode(), "ホームのパス": str(pathlib.Path.home()).encode(), "ユーザー名": pathlib.Path.home().name.encode()}; words.update({f"禁止語{i}": w.lower().encode() for i, w in enumerate(os.environ.get("IPL_BAN", "").split("|"), 1) if w})
    hit = 0
    for f in fs:
        b = (ROOT / f).read_bytes()
        if f.endswith(".pdf"):
            for m in re.findall(rb"stream\r?\n(.*?)endstream", b, re.S):
                try: b += zlib.decompressobj().decompress(m)
                except zlib.error: pass
        if f.endswith((".skill", ".zip")):
            import io, zipfile; z = zipfile.ZipFile(io.BytesIO(b)); b += b"".join(z.read(n) for n in z.namelist())
        low = b.lower(); bad = [k for k, w in words.items() if (w in low if k.startswith("禁止語") else w in b)]
        if f.startswith("data/"): bad.append("生データ")
        if re.search(rb"Authorization: Token [0-9A-Za-z]{16,}", b): bad.append("認証ヘッダー")
        if bad: hit += 1; print("混入", f, bad)
    print(f"{len(fs)}ファイルを検査、混入 {hit}件"); sys.exit(1 if hit else 0)

# ---------- PDF と一覧ページ ----------
def cmd_pdf(slug):
    c = cfg(slug); out = ROOT / "docs" / (c.get("out_slug") or slug)
    ch = os.environ.get("CHROME") or next((p for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chrome")) if p and os.path.exists(p)), None)
    if not ch: sys.exit("Chrome が見つかりません。環境変数 CHROME に実行ファイルのパスを指定してください")
    if not c.get("base_url"): print("注意：base_url が空のため、PDF 内の対応表へのリンクにローカルのパスが入る。公開するなら設定して build からやり直す")
    f = out / "report.pdf"; t0 = time.time()
    subprocess.run([ch, "--headless=new", "--no-pdf-header-footer", "--window-size=744,1100", "--virtual-time-budget=15000", f"--print-to-pdf={f}", (out / "index.html").as_uri() + "#pdf"], capture_output=True, timeout=180)
    if not f.exists() or f.stat().st_mtime < t0 - 1: sys.exit("PDF を生成できませんでした")
    print("pdf", f, f"{f.stat().st_size // 1024}KB", len(re.findall(rb"/Type\s*/Page\b", f.read_bytes())), "ページ")

def cmd_index():
    """docs/reports.json（掲載レポートの台帳）を集計済みのテーマで更新し、docs/index.html を作る。"""
    reg = ROOT / "docs" / "reports.json"; L = json.loads(reg.read_text()) if reg.exists() else []
    for p in sorted(ROOT.glob("themes/*/config.json")):
        c = json.load(open(p)); o = c.get("out_slug") or c["slug"]; rp = ROOT / "data" / "pf_scite" / c["slug"] / "result.json"
        if not rp.exists() or not (ROOT / "docs" / o / "index.html").exists(): continue
        k = json.load(open(rp))["kpi"]; e = {"slug": o, "title": c.get("index_title") or c["title"], "fam": k["fam"], "paper": k["paper"], "summary": c.get("index_summary", ""), "group": "main"}
        i = next((i for i, x in enumerate(L) if x["slug"] == o), None)
        if i is None: L.insert(0, e)
        else: L[i] = e
    (ROOT / "docs").mkdir(exist_ok=True); reg.write_text(json.dumps(L, ensure_ascii=False, indent=1)); (ROOT / "docs" / ".nojekyll").touch(); E = html.escape
    def row(r):
        d = ROOT / "docs" / r["slug"]; ex = "".join(f'<a class="x" href="{r["slug"]}/{f}">{t}</a>' for f, t in (("report.pdf", "PDF"), ("slides.html", "スライド"), ("applicant_names.csv", "名寄せ対応表")) if (d / f).exists())
        return f'<div class="item"><a href="{r["slug"]}/">{E(r["title"])}</a><span>特許 {r["fam"]:,}ファミリー<br>論文 {r["paper"]:,}件</span><p>{E(r["summary"])}{"<br>" + ex if ex else ""}</p></div>'
    main = "".join(row(r) for r in L if r["group"] == "main"); tr = "".join(row(r) for r in L if r["group"] != "main")
    h = (HERE / "index_template.html").read_text().replace("__MAIN__", main).replace("__TRIAL__", f'<h2>初期の試行（公開データ版）</h2><p>特許にGoogle Patents Public Data、論文にOpenAlexを使った、開始当初のレポートです。</p><div class="list">{tr}</div>' if tr else "")
    (ROOT / "docs" / "index.html").write_text(h); print("index", [r["slug"] for r in L])

CMDS = {"init": cmd_init, "probe": cmd_probe, "fetch": cmd_fetch, "labels": cmd_labels, "scite": cmd_scite, "terms": cmd_terms, "names": cmd_names, "inspect": cmd_inspect, "sample": cmd_sample,
        "analyze": cmd_analyze, "check": cmd_check, "build": cmd_build, "pdf": cmd_pdf, "index": cmd_index, "scan": cmd_scan}
if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS: sys.exit(__doc__)
    CMDS[sys.argv[1]](*sys.argv[2:])
