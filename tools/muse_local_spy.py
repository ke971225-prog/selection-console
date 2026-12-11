#!/usr/bin/env python3
"""
Muse Local DTC Competitor Spy v2.1.0 (Residential-IP Edition)
- Zero external pip dependencies (Python 3 stdlib only)
- Runs directly on Muse's own dynamic residential IP (never touches user's local PC IP)
- Queries CrUX Top 1M + Tranco Top 1M traffic tier from VPS zero-anti-scraping local rank DB
- Fetches /products.json, /products/<handle>.js, /sitemap.xml, on-site review velocity
  (Judge.me / Okendo / Stamped / Loox / JSON-LD), and Trustpilot __NEXT_DATA__ (1-3 star pain points)
- Queries New Site Radar (--radar) and Google+YouTube+Amazon keyword expansion (--keywords) via VPS
- Calculates break-even ROAS & light-parcel unit economics locally
- Supports BOTH CLI mode and local stdio MCP mode (--mcp)

Usage:
  CLI inspect:    python3 muse_local_spy.py https://example.com/products/item
  CLI traffic:    python3 muse_local_spy.py --traffic domain1.com domain2.com
  CLI trustpilot: python3 muse_local_spy.py --trustpilot example.com
  CLI radar:      python3 muse_local_spy.py --radar [EN|DE|FR|ES|ALL]
  CLI keywords:   python3 muse_local_spy.py --keywords "sauna hat" [US|UK|DE|FR|ES|NL]
  Local MCP:      python3 muse_local_spy.py --mcp
"""
import datetime
import json
import os
import re
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request

SPY_API_BASE = os.environ.get("SPY_API_BASE", "https://spy-mcp.vibecoding.best")
SPY_API_TOKEN = os.environ.get("SPY_API_TOKEN", "")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def normalize_domain(raw: str) -> str:
    s = (raw or "").strip().lower()
    if "://" in s:
        s = urllib.parse.urlparse(s).netloc
    else:
        s = s.split("/", 1)[0]
    s = s.split(":", 1)[0]
    return s[4:] if s.startswith("www.") else s


def normalize_origin(raw: str) -> str:
    s = (raw or "").strip()
    if not s.startswith(("http://", "https://")):
        s = "https://" + s
    p = urllib.parse.urlparse(s)
    return f"{p.scheme}://{p.netloc}"


def http_get(url: str, timeout: int = 12, headers=None):
    hdrs = {
        "User-Agent": UA,
        "Accept": "application/json, text/html, application/xml, text/xml, */*",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(2_500_000).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)


def _parse_iso_date(s: str):
    if not s:
        return None
    m = re.search(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        try:
            return datetime.datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
        except Exception:
            return None
    return None


def query_traffic_vps(domains):
    if isinstance(domains, str):
        domains = [d.strip() for d in domains.split(",") if d.strip()]
    q = urllib.parse.urlencode({"domains": ",".join(domains[:200]), "token": SPY_API_TOKEN})
    st, txt = http_get(f"{SPY_API_BASE}/api/traffic?{q}", timeout=10)
    if st == 200:
        try:
            return json.loads(txt)
        except Exception:
            pass
    return {"ok": False, "error": f"VPS traffic API HTTP {st}"}


def query_radar_vps(lang="ALL", min_q=1.5, shopify_only=False, limit=25):
    q = urllib.parse.urlencode({"lang": lang, "min_q": min_q, "shopify_only": "1" if shopify_only else "0", "limit": limit, "token": SPY_API_TOKEN})
    st, txt = http_get(f"{SPY_API_BASE}/api/radar?{q}", timeout=15)
    if st == 200:
        try:
            return json.loads(txt)
        except Exception:
            pass
    return {"ok": False, "error": f"VPS radar API HTTP {st}"}


def query_keywords_vps(seed, market="US", include_modifiers=True):
    q = urllib.parse.urlencode({"seed": seed, "market": market, "modifiers": "1" if include_modifiers else "0", "token": SPY_API_TOKEN})
    st, txt = http_get(f"{SPY_API_BASE}/api/keywords?{q}", timeout=20)
    if st == 200:
        try:
            return json.loads(txt)
        except Exception:
            pass
    return {"ok": False, "error": f"VPS keywords API HTTP {st}"}


def scan_sitemap_local(origin: str):
    st, xml = http_get(f"{origin}/sitemap.xml", timeout=10)
    if st != 200 or not xml:
        return {"ok": False, "http_status": st}
    locs = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml, flags=re.I)
    is_index = "<sitemapindex" in xml.lower()
    sub_sitemaps = [u for u in locs if ".xml" in u.lower()] if is_index else []
    total_urls = product_urls = blog_urls = 0
    if is_index and sub_sitemaps:
        for sub in sub_sitemaps[:6]:
            st2, x2 = http_get(sub, timeout=8)
            if st2 == 200 and x2:
                sl = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", x2, flags=re.I)
                total_urls += len(sl)
                if "product" in sub.lower():
                    product_urls += len(sl)
                elif any(k in sub.lower() for k in ("blog", "post", "article")):
                    blog_urls += len(sl)
                else:
                    product_urls += sum(1 for u in sl if "/products/" in u.lower())
                    blog_urls += sum(1 for u in sl if "/blogs/" in u.lower() or "/blog/" in u.lower())
    else:
        total_urls = len(locs)
        product_urls = sum(1 for u in locs if "/products/" in u.lower())
        blog_urls = sum(1 for u in locs if "/blogs/" in u.lower() or "/blog/" in u.lower())
    seo = "HEAVY_SEO" if (blog_urls >= 100 or total_urls >= 1000) else ("MODERATE_SEO" if (blog_urls >= 20 or total_urls >= 200) else "LIGHT_SEO")
    return {"ok": True, "total_urls": total_urls, "product_urls": product_urls, "blog_urls": blog_urls, "seo_thickness": seo}


def fetch_shopify_local(url: str):
    origin = normalize_origin(url)
    parsed = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    out = {"ok": False, "origin": origin, "is_shopify": False}
    m = re.search(r"/products/([^/?#]+)", parsed.path)
    if m:
        handle = m.group(1)
        st_p, txt_p = http_get(f"{origin}/products/{handle}.js", timeout=10)
        if st_p == 200 and txt_p.strip().startswith("{"):
            pj = json.loads(txt_p)
            vs = pj.get("variants") or []
            wg = [v.get("weight") for v in vs if isinstance(v.get("weight"), (int, float)) and v.get("weight") > 0]
            pr = [round(v.get("price", 0) / 100.0, 2) for v in vs if isinstance(v.get("price"), (int, float))]
            out["target_product"] = {
                "id": pj.get("id"),
                "title": pj.get("title"),
                "available": pj.get("available"),
                "price_min": min(pr) if pr else None,
                "price_max": max(pr) if pr else None,
                "weight_grams_max": max(wg) if wg else None,
                "weight_lbs_max": round(max(wg) / 453.592, 2) if wg else None,
                "url": f"{origin}/products/{handle}",
            }
            out["is_shopify"] = True

    st, txt = http_get(f"{origin}/products.json?limit=250", timeout=12)
    if st != 200 or not txt.strip().startswith("{"):
        out["catalog_http_status"] = st
        if out.get("target_product"):
            out["ok"] = True
        return out

    products = (json.loads(txt) or {}).get("products") or []
    out["ok"] = True
    out["is_shopify"] = True
    out["product_count"] = len(products)
    prices, weights = [], []
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    new_30d = 0
    for p in products:
        dt = _parse_iso_date(p.get("created_at") or "")
        if dt and (now_utc - dt).days <= 30:
            new_30d += 1
        for v in p.get("variants") or []:
            try:
                val = float(v.get("price", 0))
                if val > 0:
                    prices.append(val)
            except Exception:
                pass
            if isinstance(v.get("grams"), (int, float)) and v["grams"] > 0:
                weights.append(v["grams"])

    out["price_min"] = round(min(prices), 2) if prices else None
    out["price_median"] = round(statistics.median(prices), 2) if prices else None
    out["price_max"] = round(max(prices), 2) if prices else None
    out["weight_g_median"] = round(statistics.median(weights), 1) if weights else None
    out["new_30d"] = new_30d
    out["store_focus"] = "GENERAL_OR_LARGE" if len(products) >= 120 else ("MEDIUM" if len(products) >= 40 else "FOCUSED_DTC")
    return out


def analyze_review_velocity_local(url: str, price=None, product_id=None):
    full_url = url if "://" in url else "https://" + url
    domain = normalize_domain(full_url)
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    cutoff_30d = now_utc - datetime.timedelta(days=30)

    st, html = http_get(full_url, timeout=12)
    if st != 200 or not html:
        return {"ok": False, "http_status": st}

    low = html.lower()
    apps = [a for a, sigs in [
        ("judge.me", ("judge.me", "jdgm-rev")),
        ("loox", ("loox.io", "loox-rating")),
        ("okendo", ("okendo.io", "data-oke-subscriber-id")),
        ("stamped", ("stamped.io", "stamped-main-widget")),
        ("yotpo", ("yotpo.com", "yotpo-main-widget")),
    ] if any(s in low for s in sigs)]

    agg_rating = agg_count = None
    review_dates = []
    for jb in re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, flags=re.I | re.S):
        try:
            obj = json.loads(jb.strip())
        except Exception:
            continue
        objs = obj if isinstance(obj, list) else [obj]
        for o in objs:
            if isinstance(o, dict) and isinstance(o.get("aggregateRating"), dict):
                ar = o["aggregateRating"]
                try:
                    agg_rating = float(ar.get("ratingValue")) if ar.get("ratingValue") is not None else agg_rating
                    rc = ar.get("reviewCount") or ar.get("ratingCount")
                    if rc is not None:
                        agg_count = int(float(str(rc).replace(",", "")))
                except Exception:
                    pass
            if isinstance(o, dict) and isinstance(o.get("review"), list):
                for rv in o["review"]:
                    dt = _parse_iso_date(str(rv.get("datePublished", ""))) if isinstance(rv, dict) else None
                    if dt:
                        review_dates.append(dt)

    for dstr in re.findall(r'jdgm-rev__timestamp[^>]*data-content=["\']([^"\']+)["\']', html, flags=re.I):
        dt = _parse_iso_date(dstr)
        if dt:
            review_dates.append(dt)

    if "judge.me" in apps and product_id and not review_dates:
        m_shop = re.search(r"([a-z0-9-]+\.myshopify\.com)", low)
        shop_dom = m_shop.group(1) if m_shop else domain
        q = urllib.parse.urlencode({"url": shop_dom, "shop_domain": shop_dom, "platform": "shopify", "page": 1, "per_page": 25, "product_id": str(product_id)})
        st_j, txt_j = http_get(f"https://judge.me/reviews/reviews_for_widget?{q}", timeout=10)
        if st_j == 200 and txt_j.strip().startswith("{"):
            jhtml = json.loads(txt_j).get("html") or ""
            for dstr in re.findall(r'data-content=["\'](\d{4}-\d{2}-\d{2}[^"\']*)["\']', jhtml):
                dt = _parse_iso_date(dstr)
                if dt:
                    review_dates.append(dt)

    m_oke = re.search(r'data-oke-subscriber-id=["\']([a-z0-9-]+)["\']', html, flags=re.I)
    if m_oke and product_id:
        st_o, txt_o = http_get(f"https://api.okendo.io/v1/stores/{m_oke.group(1)}/products/shopify-{product_id}/reviews?limit=25", timeout=10)
        if st_o == 200 and txt_o.strip().startswith("{"):
            for rv in json.loads(txt_o).get("reviews") or []:
                dt = _parse_iso_date(str(rv.get("dateCreated", "")))
                if dt:
                    review_dates.append(dt)

    reviews_30d = sum(1 for dt in review_dates if dt >= cutoff_30d)
    est_orders = [round(reviews_30d / 0.05), round(reviews_30d / 0.02)] if reviews_30d > 0 else None
    est_gmv = [round(est_orders[0] * price), round(est_orders[1] * price)] if (est_orders and price) else None
    return {
        "ok": True,
        "review_apps": apps,
        "aggregate_rating": agg_rating,
        "total_reviews": agg_count,
        "reviews_last_30d": reviews_30d if review_dates else None,
        "est_monthly_orders": est_orders,
        "est_monthly_gmv_usd": est_gmv,
    }


def estimate_economics_local(price: float, weight_g=None, unit_cost_usd=None):
    sp = float(price)
    shipping = round(max(4.50, 3.50 + float(weight_g) * 0.014), 2) if isinstance(weight_g, (int, float)) and weight_g > 0 else 7.50
    cogs = round(float(unit_cost_usd), 2) if isinstance(unit_cost_usd, (int, float)) and unit_cost_usd > 0 else round(max(3.0, sp * 0.16), 2)
    fee = round(sp * 0.029 + 0.30, 2)
    landed = round(cogs + shipping + fee, 2)
    profit = round(sp - landed, 2)
    roas = round(sp / profit, 2) if profit > 0 else None
    return {
        "selling_price_usd": sp,
        "unit_cost_usd": cogs,
        "shipping_est_usd": shipping,
        "landed_cost_usd": landed,
        "gross_profit_usd": profit,
        "gross_margin_pct": round((profit / sp) * 100, 1),
        "breakeven_roas": roas,
    }


def fetch_trustpilot_local(domain_or_url: str):
    dom = normalize_domain(domain_or_url)
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    cutoff_30d = now_utc - datetime.timedelta(days=30)

    st, html = http_get(f"https://www.trustpilot.com/review/{dom}", timeout=12)
    if st == 404:
        return {"ok": True, "domain": dom, "listed": False, "note": "Not listed on Trustpilot"}
    if st != 200:
        return {"ok": False, "domain": dom, "http_status": st, "error": "BLOCKED_403_USE_BROWSER" if st == 403 else f"HTTP {st}"}

    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, flags=re.S)
    if not m:
        return {"ok": False, "domain": dom, "error": "No __NEXT_DATA__ found"}

    pp = json.loads(m.group(1)).get("props", {}).get("pageProps", {})
    bu = pp.get("businessUnit") or {}
    revs = pp.get("reviews") or []
    r30 = 0
    verified = 0
    for rv in revs:
        dt = _parse_iso_date((rv.get("dates") or {}).get("publishedDate") or "")
        if dt and dt >= cutoff_30d:
            r30 += 1
        if (rv.get("labels") or {}).get("verification", {}).get("isVerified"):
            verified += 1

    negatives = []
    st_n, html_n = http_get(f"https://www.trustpilot.com/review/{dom}?stars=1&stars=2&stars=3", timeout=12)
    if st_n == 200:
        mn = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html_n, flags=re.S)
        if mn:
            nrevs = json.loads(mn.group(1)).get("props", {}).get("pageProps", {}).get("reviews") or []
            for rv in nrevs[:10]:
                negatives.append({
                    "stars": rv.get("rating"),
                    "date": ((rv.get("dates") or {}).get("publishedDate") or "")[:10],
                    "title": (rv.get("title") or "")[:100],
                    "text": (rv.get("text") or "").replace("\n", " ")[:240],
                })

    return {
        "ok": True,
        "domain": dom,
        "listed": True,
        "display_name": bu.get("displayName"),
        "trust_score": bu.get("trustScore"),
        "total_reviews": bu.get("numberOfReviews"),
        "page1_reviews_last_30d": r30,
        "page1_verified_ratio": round(verified / len(revs), 2) if revs else None,
        "recent_1_to_3_star_pain_points": negatives,
    }


def inspect_local(url: str, unit_cost_usd=None):
    origin = normalize_origin(url)
    tr = query_traffic_vps([url])
    traffic = (tr.get("results") or [{}])[0] if tr.get("ok") else {"error": tr.get("error")}
    sitemap = scan_sitemap_local(origin)
    shopify = fetch_shopify_local(url)
    tp = shopify.get("target_product") or {}
    price = tp.get("price_min") or shopify.get("price_median")
    weight_g = tp.get("weight_grams_max") or shopify.get("weight_g_median")
    reviews = analyze_review_velocity_local(url, price=price, product_id=tp.get("id"))
    economics = estimate_economics_local(price, weight_g=weight_g, unit_cost_usd=unit_cost_usd) if price else None
    return {
        "ok": True,
        "mode": "muse_local_residential_ip_v2",
        "url": url,
        "domain": normalize_domain(url),
        "traffic": traffic,
        "sitemap": sitemap,
        "shopify": shopify,
        "review_velocity": reviews,
        "unit_economics": economics,
    }


def run_stdio_mcp():
    tools = [
        {"name": "inspect_dtc_site_local", "description": "Inspect a DTC/Shopify site from Muse local residential IP (Shopify catalog/weight/price + sitemap + VPS CrUX/Tranco traffic + 30d review velocity + break-even ROAS).", "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}, "unit_cost_usd": {"type": "number"}}, "required": ["url"]}},
        {"name": "check_traffic_batch", "description": "Query up to 200 domains for free CrUX/Tranco traffic tiers via VPS local DB.", "inputSchema": {"type": "object", "properties": {"domains": {"type": "array", "items": {"type": "string"}}}, "required": ["domains"]}},
        {"name": "fetch_trustpilot_reviews", "description": "Fetch Trustpilot TrustScore, 30d review velocity, and 1-3 star pain points via __NEXT_DATA__ from Muse residential IP.", "inputSchema": {"type": "object", "properties": {"domain": {"type": "string"}}, "required": ["domain"]}},
        {"name": "fetch_new_dtc_radar", "description": "Fetch newly launched Shopify/DTC stores and fresh product keywords from New Site Radar via VPS.", "inputSchema": {"type": "object", "properties": {"lang": {"type": "string"}, "shopify_only": {"type": "boolean"}, "limit": {"type": "integer"}}}},
        {"name": "expand_keywords", "description": "Expand a seed keyword across Google, YouTube, and Amazon buyer autocomplete via VPS.", "inputSchema": {"type": "object", "properties": {"seed": {"type": "string"}, "market": {"type": "string"}}, "required": ["seed"]}},
    ]
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        m = msg.get("method", "")
        rid = msg.get("id")
        if m == "notifications/initialized":
            continue
        if m == "initialize":
            resp = {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "muse-local-spy", "version": "2.1.0"}}}
        elif m == "tools/list":
            resp = {"jsonrpc": "2.0", "id": rid, "result": {"tools": tools}}
        elif m == "tools/call":
            p = msg.get("params") or {}
            name = p.get("name")
            args = p.get("arguments") or {}
            if name == "inspect_dtc_site_local":
                res = inspect_local(args["url"], unit_cost_usd=args.get("unit_cost_usd"))
            elif name == "fetch_trustpilot_reviews":
                res = fetch_trustpilot_local(args["domain"])
            elif name == "fetch_new_dtc_radar":
                res = query_radar_vps(lang=args.get("lang", "ALL"), shopify_only=bool(args.get("shopify_only", False)), limit=int(args.get("limit", 25)))
            elif name == "expand_keywords":
                res = query_keywords_vps(seed=args["seed"], market=args.get("market", "US"))
            else:
                res = query_traffic_vps(args.get("domains", []))
            resp = {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]}}
        else:
            resp = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Unsupported: {m}"}}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--mcp":
        run_stdio_mcp()
    elif len(sys.argv) >= 3 and sys.argv[1] == "--traffic":
        print(json.dumps(query_traffic_vps(sys.argv[2:]), ensure_ascii=False, indent=2))
    elif len(sys.argv) >= 3 and sys.argv[1] == "--trustpilot":
        print(json.dumps(fetch_trustpilot_local(sys.argv[2]), ensure_ascii=False, indent=2))
    elif len(sys.argv) >= 2 and sys.argv[1] == "--radar":
        lang = sys.argv[2] if len(sys.argv) >= 3 else "ALL"
        print(json.dumps(query_radar_vps(lang=lang), ensure_ascii=False, indent=2))
    elif len(sys.argv) >= 3 and sys.argv[1] == "--keywords":
        mkt = sys.argv[3] if len(sys.argv) >= 4 else "US"
        print(json.dumps(query_keywords_vps(sys.argv[2], market=mkt), ensure_ascii=False, indent=2))
    elif len(sys.argv) >= 2:
        print(json.dumps(inspect_local(sys.argv[1]), ensure_ascii=False, indent=2))
    else:
        print("Usage: python3 muse_local_spy.py <url> | --traffic <d1> <d2> | --trustpilot <domain> | --radar [lang] | --keywords <seed> [mkt] | --mcp", file=sys.stderr)
        sys.exit(1)
