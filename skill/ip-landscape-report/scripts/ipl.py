#!/usr/bin/env python3
"""IP-landscape pipeline (stdlib only). Usage: ipl.py <command> <theme-slug> [...]
  sql      print the BigQuery SQL for one or more themes (one scan for all)
  split    split a combined BigQuery JSON result into data/<slug>/patents.json
  papers   fetch OpenAlex aggregates and a random sample
  terms    frequent terms (to design the dictionaries)
  inspect  show sample hits for each dictionary item (to check false positives)
  analyze  aggregate everything into data/<slug>/result.json and print a summary
  build    render docs/<slug>/index.html
  check    validate a config (regexes compile, required text is filled)
  index    regenerate docs/index.html from all themes
  init     create themes/<slug>/config.json skeleton: init <slug> "<title>"
The workspace is the current directory (or $IPL_ROOT). Each theme is described by themes/<slug>/config.json."""
import sys, os, re, json, time, collections, itertools, urllib.request, urllib.parse
ROOT = os.path.abspath(os.environ.get("IPL_ROOT") or os.getcwd())  # workspace: themes/, data/, docs/
HERE = os.path.dirname(os.path.abspath(__file__))
EU = set("DE GB IT FR ES NL SE CH AT BE DK FI NO PL PT IE GR CZ HU RO SK SI HR BG LT LV EE LU CY MT IS".split())
OFF = ["CN", "US", "WO", "EP", "KR", "JP"]
ONAME = {"CN": "中国", "US": "米国", "WO": "PCT", "EP": "欧州", "KR": "韓国", "JP": "日本"}
REG = {"CN": "中国", "US": "米国", "JP": "日本", "KR": "韓国", "IN": "インド"}
IPCN = {"G06": "計算・データ処理", "G05": "制御", "H04": "通信", "G01": "計測", "G16": "特定用途ICT", "H02": "電力", "G08": "信号", "B25": "ロボット", "A61": "医療", "B60": "車両", "G11": "情報記憶", "H01": "電気素子・電池", "H10": "半導体デバイス", "H03": "電子回路", "G02": "光学", "G03": "フォトリソグラフィ", "C01": "無機化学", "C08": "高分子", "C04": "セラミックス", "B82": "ナノ技術", "C22": "合金", "B01": "化学プロセス", "C23": "被膜形成", "H05": "電気技術一般", "B32": "積層体", "C07": "有機化学", "C25": "電気化学", "B29": "樹脂成形", "C09": "塗料・接着剤", "G09": "表示", "B22": "粉末冶金", "C03": "ガラス", "H99": "その他", "B05": "塗布", "C30": "結晶成長", "G10": "音響", "B81": "マイクロ構造", "F21": "照明", "G21": "原子力"}
def cfg(slug): return json.load(open(f"{ROOT}/themes/{slug}/config.json"))
def ddir(slug):
    p = f"{ROOT}/data/{slug}"; os.makedirs(p, exist_ok=True); return p

# ---------------- patents ----------------
def cmd_sql(slugs):
    cs = [cfg(s) for s in slugs]; y0 = min(c["pat_years"][0] for c in cs); y1 = max(c["pat_years"][1] for c in cs)
    flags = ",\n    ".join(f"REGEXP_CONTAINS(txt, r'{c['patent_regex']}') AS m{i}" for i, c in enumerate(cs))
    print(f"""WITH t AS (
  SELECT publication_number, title, abstract, top_terms, LOWER(CONCAT(IFNULL(title,''),' ',IFNULL(abstract,''))) AS txt
  FROM `patents-public-data.google_patents_research.publications`),
hit AS (SELECT publication_number, title, SUBSTR(abstract,1,1500) AS abstract, ARRAY(SELECT x FROM UNNEST(top_terms) x WITH OFFSET o WHERE o < 8) AS top_terms,
    {flags}
  FROM t)
SELECT h.*, p.country_code, p.family_id, p.filing_date, p.priority_date, p.publication_date,
  ARRAY(SELECT name FROM UNNEST(p.assignee_harmonized)) AS assignees,
  ARRAY(SELECT code FROM UNNEST(p.ipc)) AS ipc
FROM hit h JOIN `patents-public-data.patents.publications` p USING (publication_number)
WHERE ({' OR '.join(f'm{i}' for i in range(len(cs)))})
  AND IF(p.priority_date > 0, p.priority_date, p.filing_date) BETWEEN {y0}0101 AND {y1}1231""")
def cmd_split(src, slugs):
    rows = json.load(open(src))
    for i, s in enumerate(slugs):
        mine = [r for r in rows if str(r[f"m{i}"]).lower() == "true"]
        json.dump(mine, open(f"{ddir(s)}/patents.json", "w"), ensure_ascii=False); print(s, len(mine))

# ---------------- papers ----------------
def oa(slug, name, params):
    p = f"{ddir(slug)}/oa_{name}.json"
    if os.path.exists(p): return json.load(open(p))
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    for k in range(4):
        try:
            d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ipl-pipeline"}), timeout=90)); break
        except Exception as e:
            if k == 3: raise
            time.sleep(5 * (k + 1))
    json.dump(d, open(p, "w"), ensure_ascii=False); time.sleep(0.4); return d
def pfilter(c, extra=""):
    return f"title_and_abstract.search:{c['paper_search']},from_publication_date:{c['paper_years'][0]}-01-01,to_publication_date:{c['paper_years'][1]}-12-31,type:article|review" + extra
def cmd_papers(slug, pages=10):
    c = cfg(slug); y1 = c["paper_years"][1]
    for name, g, extra in [("year", "publication_year", ""), ("country", "authorships.countries", ""), ("inst", "authorships.institutions.lineage", ""),
                           ("kw", "keywords.id", ""), ("kw_recent", "keywords.id", f",from_publication_date:{y1-2}-01-01")]:
        f = pfilter(c, extra) if not extra else pfilter(c).replace(f"from_publication_date:{c['paper_years'][0]}-01-01", f"from_publication_date:{y1-2}-01-01")
        d = oa(slug, name, {"filter": f, "group_by": g, "per_page": 200}); print(name, len(d["group_by"]), d["meta"].get("count"))
    for i in range(1, pages + 1):
        d = oa(slug, f"s{i:02d}", {"filter": pfilter(c), "sample": pages * 200, "seed": 42, "per_page": 200, "page": i,
                                   "select": "id,title,publication_year,abstract_inverted_index,authorships,keywords,cited_by_count"})
        if not d["results"]: break
    print("sample pages done")

# ---------------- load ----------------
def load_patents(slug, c):
    d = json.load(open(f"{ddir(slug)}/patents.json")); norm = [(re.compile(a), b) for a, b in c.get("norm", [])]
    def nm(n):
        u = n.upper()
        for rx, b in norm:
            if rx.search(u): return b
        return n
    seen = set(); u = []
    for r in sorted(d, key=lambda r: r["publication_date"]):
        k = (r["country_code"], r["family_id"])
        if k in seen: continue
        seen.add(k); pd = r["priority_date"] if r["priority_date"] not in ("0", None, 0) else r["filing_date"]
        r["year"] = int(str(pd)[:4])
        if not c["pat_years"][0] <= r["year"] <= c["pat_years"][1]: continue
        r["app"] = sorted({nm(a) for a in r["assignees"]}); r["ipc3"] = sorted({x[:3] for x in r["ipc"]})
        r["text"] = ((r["title"] or "") + ". " + (r["abstract"] or "")).lower(); u.append(r)
    first = {}
    for r in u: first.setdefault(r["family_id"], r)
    return d, u, list(first.values())
def load_papers(slug):
    recs = []; i = 1
    while os.path.exists(f"{ddir(slug)}/oa_s{i:02d}.json"):
        for w in json.load(open(f"{ddir(slug)}/oa_s{i:02d}.json"))["results"]:
            inv = w.get("abstract_inverted_index") or {}; pos = sorted((p, t) for t, ps in inv.items() for p in ps)
            ab = " ".join(t for _, t in pos); cc = None
            for a in w.get("authorships") or []:
                if a.get("author_position") == "first":
                    cs = a.get("countries") or [i_.get("country_code") for i_ in a.get("institutions") or []]
                    cc = cs[0] if cs else None
            recs.append({"title": w.get("title") or "", "year": int(w["publication_year"]), "cc": cc, "abs": bool(ab), "text": ((w.get("title") or "") + ". " + ab).lower()})
        i += 1
    return recs
def gb(slug, name): return [(g.get("key_display_name") or str(g["key"]), g["count"]) for g in json.load(open(f"{ddir(slug)}/oa_{name}.json"))["group_by"]]
def region(c): return "欧州" if c in EU else REG.get(c, "その他")
STOP = set("the a an of and or to in for on with by is are be as at from that this which it its into using used use based method methods system systems device devices according invention present comprising comprises include includes including wherein thereof can may one two first second least more than also such said each other between through during not paper propose proposed study results show high low new novel via their has have been was were these we our".split())

def cmd_terms(slug, n=70):
    c = cfg(slug); _, u, _ = load_patents(slug, c); pp = load_papers(slug)
    for label, rs in [("PATENT", u), ("PAPER", pp)]:
        cnt = collections.Counter()
        for r in rs:
            w = [x for x in re.findall(r"[a-z][a-z\-]{2,}", r["text"])]
            cnt.update({a + " " + b for a, b in zip(w, w[1:]) if a not in STOP and b not in STOP})
        print(label, len(rs), "; ".join(f"{k}({v})" for k, v in cnt.most_common(int(n))))
def cmd_inspect(slug, k=3):
    c = cfg(slug); _, u, _ = load_patents(slug, c); pp = load_papers(slug); import random; random.seed(1)
    for cat, dd in c["dict"].items():
        for name, rx in dd.items():
            r_ = re.compile(rx); hp = [r for r in u if r_.search(r["text"])]; ha = [r for r in pp if r_.search(r["text"])]
            ex = []
            for r in random.sample(hp, min(int(k), len(hp))) + random.sample(ha, min(int(k), len(ha))):
                m = r_.search(r["text"]); ex.append(r["text"][max(0, m.start() - 25):m.end() + 20].replace("\n", " "))
            print(f"[{name}] pat {len(hp)}/{len(u)} pap {len(ha)}/{len(pp)} :: " + " | ".join(ex))

# ---------------- analyze ----------------
def cmd_analyze(slug):
    c = cfg(slug); d, u, fam = load_patents(slug, c); pp = load_papers(slug); D = {}
    py0, py1 = c["pat_years"]; ay0, ay1 = c["paper_years"]; years = list(range(min(py0, ay0), ay1 + 1))
    gy = dict(gb(slug, "year")); fy = collections.Counter(r["year"] for r in fam)
    D["trend"] = {"years": years, "patent": [fy.get(y, 0) if py0 <= y <= py1 else None for y in years], "paper": [gy.get(str(y), 0) for y in years]}
    ym = collections.Counter((r["year"], r["country_code"]) for r in u); yy = list(range(py0, py1 + 1))
    D["office"] = {"years": yy, "series": [{"name": ONAME[o], "data": [ym[(y, o)] for y in yy]} for o in OFF]}
    cu = collections.Counter(r["country_code"] for r in u)
    D["officeShare"] = [{"name": ONAME[o], "value": cu[o]} for o in sorted(OFF, key=lambda o: -cu[o])] + [{"name": "その他", "value": sum(v for k, v in cu.items() if k not in OFF)}]
    fa = [r for r in pp if r["cc"]]; cr = collections.Counter(region(r["cc"]) for r in fa)
    D["paperShare"] = [{"name": k, "value": v} for k, v in cr.most_common() if k != "その他"] + [{"name": "その他", "value": cr["その他"]}]
    n = (ay1 - ay0 + 1) // 4; per = [(ay0 + i * n, ay1 if i == 3 else ay0 + (i + 1) * n - 1) for i in range(4)]
    D["paperRegion"] = {"periods": [f"{a}-{str(b)[2:]}" for a, b in per], "series": [{"name": g, "data": [round(100 * sum(1 for r in fa if a <= r["year"] <= b and region(r["cc"]) == g) / max(1, sum(1 for r in fa if a <= r["year"] <= b)), 1) for a, b in per]} for g in [k for k, _ in cr.most_common() if k != "その他"][:5]]}
    ja = c.get("ja", {})
    def top(rs, k): return [[ja.get(a, a.title() if a.isascii() and a.isupper() and len(a) > 5 else a), v] for a, v in collections.Counter(a for r in rs for a in r["app"]).most_common(k)]
    D["appAll"] = top(fam, 15); D["appOffice"] = {ONAME[o]: top([r for r in u if r["country_code"] == o], 6) for o in ["CN", "US", "EP", "KR", "JP"]}
    D["inst"] = [[ja.get(k, k), v] for k, v in sorted(gb(slug, "inst"), key=lambda t: -t[1]) if not re.search(r"Department of|Ministry|Government|Office of Science|National Research Council|^Institute of Physics$", k)][:15]
    c3 = collections.Counter(x for r in u for x in r["ipc3"]); D["ipc"] = [[f"{k} {IPCN.get(k, '')}".strip(), round(100 * v / len(u), 1)] for k, v in c3.most_common(12)]
    ptx = [r for r in u if len(r["text"]) > 150]; atx = [r for r in pp if r["abs"]]
    def rate(rs, rx): return round(100 * sum(1 for r in rs if rx.search(r["text"])) / max(1, len(rs)), 1)
    items = [(cat, nme, re.compile(rx)) for cat, dd in c["dict"].items() for nme, rx in dd.items()]; cats = list(c["dict"].keys())
    D["cats"] = cats; D["cmp"] = {cat: sorted([[nme, rate(ptx, rx), rate(atx, rx)] for ct, nme, rx in items if ct == cat], key=lambda r: -(r[1] + r[2]))[:16] for cat in cats}
    pm = py0 + (py1 - py0 + 1) // 2 + 1; am = ay0 + (ay1 - ay0 + 1) // 2
    pe = [r for r in ptx if r["year"] < pm]; pl = [r for r in ptx if r["year"] >= pm]; ae = [r for r in atx if r["year"] < am]; al = [r for r in atx if r["year"] >= am]
    D["shiftLabels"] = [f"特許 {py0}-{str(pm-1)[2:]}", f"特許 {pm}-{str(py1)[2:]}", f"論文 {ay0}-{str(am-1)[2:]}", f"論文 {am}-{str(ay1)[2:]}"]
    sh = [[nme, rate(pe, rx), rate(pl, rx), rate(ae, rx), rate(al, rx)] for _, nme, rx in items]
    want = c.get("shift"); D["shift"] = [r for r in sh if r[0] in want] if want else sorted(sh, key=lambda r: -abs(r[2] - r[1]) - abs(r[4] - r[3]))[:12]
    def recent(rs, rx, lo):
        h = [r for r in rs if rx.search(r["text"])]; return (round(100 * sum(1 for r in h if r["year"] >= lo) / len(h)) if h else 0, len(h))
    rec = [(nme, ct) + recent(atx, rx, ay1 - 2) for ct, nme, rx in items]
    D["recent"] = [[a, b, p] for a, b, p, k in sorted(rec, key=lambda t: -t[2]) if k >= 15][:18]
    D["recentBase"] = round(100 * sum(1 for r in atx if r["year"] >= ay1 - 2) / max(1, len(atx)))
    recp = [(nme, ct) + recent(ptx, rx, py1 - 2) for ct, nme, rx in items]
    D["recentPat"] = [[a, b, p] for a, b, p, k in sorted(recp, key=lambda t: -t[2]) if k >= 15][:18]
    D["recentPatBase"] = round(100 * sum(1 for r in ptx if r["year"] >= py1 - 2) / max(1, len(ptx)))
    ka = dict(gb(slug, "kw")); kr = dict(gb(slug, "kw_recent")); tot = sum(gy.values()); trec = sum(v for k, v in gy.items() if int(k) >= ay1 - 2)
    kws = sorted([(k, v, round(100 * kr.get(k, 0) / v)) for k, v in ka.items() if v >= max(15, tot * 0.004) and k in kr], key=lambda t: -t[2])
    D["kwUp"] = kws[:14]; D["kwDown"] = kws[-8:]; D["kwBase"] = round(100 * trec / tot)
    def network(rs, minc):
        hit = {nme: {i for i, r in enumerate(rs) if rx.search(r["text"])} for _, nme, rx in items}; N = len(rs); links = []
        for (c1, n1, _), (c2, n2, _) in itertools.combinations(items, 2):
            k = len(hit[n1] & hit[n2])
            if k >= minc:
                lift = k * N / (len(hit[n1]) * len(hit[n2]))
                if lift >= 1.4: links.append({"source": n1, "target": n2, "value": round(lift, 2), "count": k})
        best = collections.defaultdict(list)
        for l in sorted(links, key=lambda l: -l["value"]):
            for k in ("source", "target"): best[l[k]].append(l)
        keep = {id(l) for v in best.values() for l in v[:3]}; links = [l for l in links if id(l) in keep]
        used = {l["source"] for l in links} | {l["target"] for l in links}
        return {"nodes": [{"name": nme, "category": cats.index(ct), "value": len(hit[nme]), "symbolSize": 8 + 34 * (len(hit[nme]) / N) ** 0.5} for ct, nme, _ in items if nme in used], "links": links}
    D["netPaper"] = network(atx, max(8, len(atx) // 200)); D["netPatent"] = network(ptx, max(8, len(ptx) // 300))
    D["kpi"] = {"pub": len(d), "fam": len(fam), "paper": tot, "top_office": D["officeShare"][0]["name"], "top_office_pct": round(100 * max(cu[o] for o in OFF) / len(u)), "top_region": D["paperShare"][0]["name"], "top_region_pct": round(100 * D["paperShare"][0]["value"] / len(fa))}
    json.dump(D, open(f"{ddir(slug)}/result.json", "w"), ensure_ascii=False)
    P = print; P("KPI", D["kpi"], "units", len(u), "ptx", len(ptx), "atx", len(atx))
    P("TREND pat", D["trend"]["patent"], "pap", D["trend"]["paper"])
    P("OFFICE", [(s["name"], s["data"]) for s in D["office"]["series"]]); P("OSHARE", [(x["name"], x["value"]) for x in D["officeShare"]])
    P("PSHARE", [(x["name"], x["value"]) for x in D["paperShare"]], "EUtop", collections.Counter(r["cc"] for r in fa if r["cc"] in EU).most_common(4), "other", collections.Counter(r["cc"] for r in fa if region(r["cc"]) == "その他").most_common(5))
    P("PREGION", D["paperRegion"]); P("APPALL", D["appAll"]); P("APPOFF", D["appOffice"]); P("INST", D["inst"]); P("IPC", D["ipc"])
    for a, _ in collections.Counter(a for r in fam for a in r["app"]).most_common(8):
        mine = [r for r in fam if a in r["app"]]; t = collections.Counter(x for r in mine for x in r["top_terms"])
        P("  APPTERMS", a, "|", "; ".join(k for k, _ in t.most_common(9)))
    for a, _ in collections.Counter(a for r in fam for a in r["app"]).most_common(10):
        mine = [r for r in ptx if a in r["app"]]; sc = sorted(((rate(mine, rx) / max(0.5, rate(ptx, rx)), nme, rate(mine, rx)) for _, nme, rx in items if rate(mine, rx) >= 4), reverse=True)[:5]
        P("  APPDICT", a, len(mine), "|", "; ".join(f"{nme} {v}%(x{l:.1f})" for l, nme, v in sc))
    P("CMP", D["cmp"]); P("SHIFT", D["shiftLabels"], sorted(sh, key=lambda r: -abs(r[2] - r[1]) - abs(r[4] - r[3]))[:14])
    P("RECENT paper base", D["recentBase"], D["recent"][:12]); P("RECENT patent base", D["recentPatBase"], D["recentPat"][:10])
    P("KW base", D["kwBase"], "UP", D["kwUp"], "DOWN", D["kwDown"])
    for nm_, g in [("NETPAPER", D["netPaper"]), ("NETPAT", D["netPatent"])]:
        P(nm_, [(l["source"], l["target"], l["value"]) for l in sorted(g["links"], key=lambda l: -l["value"])[:12]])

def cmd_build(slug):
    c = cfg(slug); D = json.load(open(f"{ddir(slug)}/result.json")); D["text"] = c["text"]; D["title"] = c["title"]
    D["meta"] = {"pat": f"{c['pat_years'][0]}〜{c['pat_years'][1]}年", "pap": f"{c['paper_years'][0]}〜{c['paper_years'][1]}年", "made": c.get("made", time.strftime("%Y年%m月"))}
    h = open(f"{HERE}/report_template.html").read().replace("__TITLE__", c["title"]).replace("__DATA__", json.dumps(D, ensure_ascii=False)).replace("__ECHARTS__", open(f"{HERE}/vendor/echarts.min.js").read())
    os.makedirs(f"{ROOT}/docs/{slug}", exist_ok=True); open(f"{ROOT}/docs/{slug}/index.html", "w").write(h); print("built", slug, len(h))

TEXT_KEYS = ["summary", "lead", "definition", "pat_cond", "paper_cond", "trend", "country", "app_table", "players", "inst", "ipc", "cmp", "net", "shift", "recent", "map", "conclusions"]
def cmd_init(slug, title):
    p = f"{ROOT}/themes/{slug}"; os.makedirs(p, exist_ok=True)
    if os.path.exists(f"{p}/config.json"): sys.exit("config already exists")
    y = time.localtime().tm_year
    c = {"slug": slug, "title": title, "patent_regex": "", "paper_search": "", "pat_years": [y - 12, y - 3], "paper_years": [y - 12, y - 1],
         "dict": {"課題": {}, "用途": {}, "要素技術": {}}, "norm": [], "ja": {}, "shift": None, "made": time.strftime("%Y年%m月"), "text": {k: "" for k in TEXT_KEYS}}
    json.dump(c, open(f"{p}/config.json", "w"), ensure_ascii=False, indent=1); print("created", f"{p}/config.json")
def cmd_check(slug):
    c = cfg(slug); bad = []
    for k in ["patent_regex", "paper_search"]:
        if not c.get(k): bad.append(f"{k} is empty")
    for cat, dd in c["dict"].items():
        if not dd: bad.append(f"dict[{cat}] is empty")
        for n, rx in dd.items():
            try: re.compile(rx)
            except re.error as e: bad.append(f"regex {cat}/{n}: {e}")
    for a, b in c.get("norm", []):
        try: re.compile(a)
        except re.error as e: bad.append(f"norm {a}: {e}")
    if len(c["dict"]) != 3: bad.append("dict must have exactly 3 categories")
    for k in TEXT_KEYS:
        if not c.get("text", {}).get(k): bad.append(f"text.{k} is empty")
    names = {n for dd in c["dict"].values() for n in dd}
    for n in c.get("shift") or []:
        if n not in names: bad.append(f"shift item not in dict: {n}")
    for f in ["patents.json", "oa_year.json", "oa_s01.json", "result.json"]:
        if not os.path.exists(f"{ddir(slug)}/{f}"): bad.append(f"missing data/{slug}/{f}")
    print("\n".join(bad) if bad else "OK"); sys.exit(1 if bad else 0)
def cmd_index():
    import glob, html
    items = []
    for p in sorted(glob.glob(f"{ROOT}/themes/*/config.json")):
        c = json.load(open(p)); r = f"{ROOT}/data/{c['slug']}/result.json"
        if not os.path.exists(f"{ROOT}/docs/{c['slug']}/index.html") or not os.path.exists(r): continue
        k = json.load(open(r))["kpi"]; items.append([c["slug"], c["title"].replace("に関する論文・特許調査分析", ""), k["fam"], k["paper"], c["text"].get("summary", "")])
    ex = f"{ROOT}/themes/_extra.json"
    if os.path.exists(ex): items += json.load(open(ex))
    rows = "".join(f'<div class="item"><a href="{s}/">{html.escape(t)}</a><span>特許 {f:,}ファミリー<br>論文 {a:,}件</span><p>{html.escape(d)}</p></div>' for s, t, f, a, d in items)
    h = open(f"{HERE}/index_template.html").read().replace("__ITEMS__", rows); os.makedirs(f"{ROOT}/docs", exist_ok=True)
    open(f"{ROOT}/docs/index.html", "w").write(h); open(f"{ROOT}/docs/.nojekyll", "a").close(); print("index:", [i[0] for i in items])

if __name__ == "__main__":
    cmd, a = sys.argv[1], sys.argv[2:]
    {"sql": lambda: cmd_sql(a), "split": lambda: cmd_split(a[0], a[1:]), "papers": lambda: cmd_papers(a[0], *(int(x) for x in a[1:])), "terms": lambda: cmd_terms(*a),
     "inspect": lambda: cmd_inspect(*a), "analyze": lambda: cmd_analyze(a[0]), "build": lambda: cmd_build(a[0]),
     "check": lambda: cmd_check(a[0]), "index": cmd_index, "init": lambda: cmd_init(a[0], a[1])}[cmd]()
