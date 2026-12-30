#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox 配置源爬取：收集候选 -> 抓取校验 -> 去重 -> 去失效 -> 输出 sources.json"""
import os, re, json, html, hashlib
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests, urllib3
urllib3.disable_warnings()

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "sources.json")
SEED = os.path.join(ROOT, "seed_sources.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36"}
TIMEOUT = 12
MAX_BODY = 3 * 1024 * 1024
MAX_TOTAL = 800

INDEX_FEEDS = [
    "https://raw.githubusercontent.com/Lightconer/tvbox-ysc-config/main/config/sources.json",
    "https://raw.githubusercontent.com/SakuraByteCore/subHub/main/sources.json",
    "https://raw.githubusercontent.com/OwnerCM/Mybox/main/config.json",
]
README_REPOS = [
    ("amoylel/tvbox-spider", "master"), ("Willie98/tvbox", "master"), ("golduck01/tvbox-json", "master"),
    ("MrJiangLong/TVBoxInterface", "master"), ("qist/tvbox", "master"), ("zhughe/tvbox", "master"),
    ("bangzili/tvbox", "main"), ("flydyfsnow/Tomorrow", "master"), ("wuxierj/TVBox", "master"),
    ("flyedzhao-eng/tvbox", "main"), ("bookbindinggithub/tvbox", "main"), ("Py-Ctrl/Tvbox", "main"),
    ("lukemin/TVBox", "main"), ("mrgaoshuiquan/tvbox-config", "main"),
]

def norm(u):
    return html.unescape(u.strip()).rstrip('.,;，。；、）)】]>"\'')

def infer_type(url):
    p = url.split("?")[0].lower()
    if ".php" in p: return "php"
    if p.endswith(".json"): return "json"
    if p.endswith((".txt", ".m3u", ".m3u8")): return "text"
    return "web"

cands = {}
def add(url, name):
    url = norm(url)
    if not url.startswith(("http://", "https://")) or len(url) > 500: return
    if any(x in url for x in ("ali213.net", "myyinghe.com/wp-", "schema.org", "w3.org", "weibo.com",
                              "static.", "share-cover", "xmlrpc.php", "youtube.com", "youtu.be",
                              "t.me/", "twitter.com")):
        return
    cands.setdefault(url, (name or url)[:40])

for path in (OUT, SEED):
    try:
        for it in json.load(open(path, encoding="utf-8")):
            if isinstance(it, dict) and it.get("url"):
                add(it["url"], it.get("name", ""))
            elif isinstance(it, str):
                add(it, "")
    except Exception as e:
        print("seed skip", path, type(e).__name__)

for url in INDEX_FEEDS:
    try:
        data = requests.get(url, headers=HEADERS, timeout=15, verify=False).json()
        items = data if isinstance(data, list) else data.get("sources", [])
        for it in items:
            if not isinstance(it, dict): continue
            us = it.get("urls") if isinstance(it.get("urls"), list) else ([it["url"]] if it.get("url") else [])
            for i, u in enumerate(us):
                if isinstance(u, str) and not u.startswith("file://"):
                    add(u, str(it.get("name", "")) + ("" if i == 0 else f"备用{i}"))
    except Exception as e:
        print("index skip", url, type(e).__name__)

for repo, br in README_REPOS:
    for base in (f"https://raw.githubusercontent.com/{repo}/{br}/README.md",
                 f"https://cdn.jsdelivr.net/gh/{repo}@{br}/README.md"):
        try:
            r = requests.get(base, headers=HEADERS, timeout=12, verify=False)
            if r.status_code != 200: continue
            for line in r.text.splitlines():
                m = re.match(r"^\s*[（(]?\d+[)）\.、]\s*([^：:]{1,30})[：:]\s*<?(https?://[^\s<>）)`]+)>?", line)
                if m:
                    if "代理" not in m.group(1): add(m.group(2), m.group(1).strip().strip("`*"))
                else:
                    m2 = re.match(r"^\s*[-*]\s*(.{1,20}?)[：:]\s*<?(https?://[^\s<>）)`]+)>?", line)
                    if m2: add(m2.group(2), m2.group(1))
            break
        except Exception:
            continue

print("候选:", len(cands))

def fetch_once(url):
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT, verify=False, stream=True, allow_redirects=True)
    if r.status_code >= 400: return None, f"http{r.status_code}", url
    buf = b""
    for chunk in r.iter_content(16384):
        buf += chunk
        if len(buf) > MAX_BODY: return None, "too_large", r.url
    return buf.decode("utf-8", errors="ignore").lstrip("\ufeff").strip(), None, r.url

def probe(item):
    url, name = item
    try:
        cur = url
        for _ in range(3):
            text, err, final_url = fetch_once(cur)
            if err: return {"ok": False, "url": url, "reason": err}
            if text and text.lstrip().lower().startswith(("<!doctype", "<html")) and len(text) < 4000:
                m = re.search(r'(?:location\.href|window\.location(?:\.href)?)\s*=\s*["\']([^"\']+)["\']', text) \
                    or re.search(r'http-equiv=["\']?refresh["\']?[^>]*url=([^"\'>\s]+)', text, re.I)
                if m:
                    nxt = m.group(1)
                    if nxt.startswith("/"): nxt = urljoin(cur, nxt)
                    if nxt.startswith(("http://", "https://")):
                        cur = nxt; continue
            break
        text = text or ""
        head = text.lstrip()[:1]
        if head in ("{", "/") and "{" in text[:300]:
            body = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))
            try:
                data = json.loads(body, strict=False)
            except Exception:
                try: data = json.loads(text, strict=False)
                except Exception: return {"ok": False, "url": url, "reason": "bad_json"}
            if not isinstance(data, dict): return {"ok": False, "url": url, "reason": "not_object"}
            sites = data.get("sites") if isinstance(data.get("sites"), list) else []
            urls = data.get("urls") if isinstance(data.get("urls"), list) else []
            lives = data.get("lives") if isinstance(data.get("lives"), list) else []
            if not (sites or urls or lives or (set(data) & {"spider", "parses", "rules", "wallpaper", "categories"})):
                return {"ok": False, "url": url, "reason": "not_tvbox"}
            sig = hashlib.sha1(json.dumps([sites, urls, lives], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            return {"ok": True, "url": url, "final": final_url, "name": name, "type": "json",
                    "sites": len(sites), "sub": len(urls),
                    "children": [(x.get("url"), x.get("name")) for x in urls if isinstance(x, dict) and x.get("url")],
                    "sig": sig}
        if text and "<html" not in text[:2000].lower() and not text.startswith("<!"):
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            http_lines = [l for l in lines if "http" in l]
            if len(http_lines) >= 2:
                sig = hashlib.sha1("\n".join(lines[:300]).encode()).hexdigest()
                return {"ok": True, "url": url, "final": final_url, "name": name, "type": "text",
                        "sites": 0, "sub": len(http_lines), "children": [], "sig": sig}
        if "<html" in text[:2000].lower() and re.search(r"(tvbox|影视仓|sites|接口)", text[:8000], re.I):
            return {"ok": True, "url": url, "final": final_url, "name": name, "type": "web",
                    "sites": 0, "sub": 0, "children": [], "sig": hashlib.sha1(text[:500].encode()).hexdigest()}
        return {"ok": False, "url": url, "reason": "unknown_format"}
    except Exception as e:
        return {"ok": False, "url": url, "reason": type(e).__name__}

alive, dead, seen = [], [], set()
todo = list(cands.items())[:MAX_TOTAL]
for depth in range(3):
    batch = [(u, n) for u, n in todo if u not in seen]
    todo = []
    for u, _ in batch: seen.add(u)
    print(f"depth {depth}: {len(batch)}")
    nxt = []
    with ThreadPoolExecutor(max_workers=36) as ex:
        for fut in as_completed([ex.submit(probe, it) for it in batch]):
            r = fut.result()
            if not r["ok"]:
                dead.append(r); continue
            alive.append(r)
            for cu, cn in r.get("children", []):
                cu = norm(cu or "")
                if cu.startswith(("http://", "https://")) and cu not in seen:
                    nxt.append((cu, (cn or "")[:24]))
    todo = nxt[:MAX_TOTAL]

print("成功:", len(alive), "失效:", len(dead))

by_final = {}
for r in alive:
    k = r.get("final") or r["url"]
    prev = by_final.get(k)
    if not prev or (r["sites"] + r["sub"]) > (prev["sites"] + prev["sub"]):
        by_final[k] = r

def score(x):
    u = x["url"]; s = x["sites"] + x["sub"]
    if "githubusercontent" in u: s += 50
    elif "jsdelivr" in u: s += 20
    elif any(k in u for k in ("ghproxy", "gh-proxy", "moeyy")): s += 10
    return s

by_sig = {}
for r in by_final.values():
    sig = r.get("sig")
    if sig not in by_sig or score(r) > score(by_sig[sig]):
        by_sig[sig] = r

final = sorted(by_sig.values(), key=lambda x: (-(x["sites"] + x["sub"]), x["name"]))
names = {}
out = []
for r in final:
    nm = (r["name"] or "未命名").strip()
    if len(nm) < 2 or nm.startswith("http"): nm = r["url"].split("//")[-1][:24]
    names[nm] = names.get(nm, 0) + 1
    if names[nm] > 1: nm = f"{nm}·{names[nm]}"
    out.append({"name": nm[:28], "url": r["url"], "type": r["type"], "sites": r["sites"], "sub": r["sub"]})

json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
stats = {}
for x in out: stats[x["type"]] = stats.get(x["type"], 0) + 1
print("去重后:", len(out), stats)
