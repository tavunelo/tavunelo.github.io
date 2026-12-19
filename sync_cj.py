import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from urllib import error, parse, request

BASE_URL = "https://developers.cjdropshipping.com/api2.0/v1"
API_KEY = os.environ.get("CJ_API_KEY", "").strip()

if not API_KEY:
    print("ERROR: CJ_API_KEY secret is missing.", file=sys.stderr)
    sys.exit(1)

# Configurable via GitHub Actions env vars if you want to tune catalog size/cost.
MAX_PRODUCTS = int(os.environ.get("CJ_MAX_PRODUCTS", "120"))
PAGE_SIZE = min(max(int(os.environ.get("CJ_PAGE_SIZE", "20")), 1), 100)
PAGES_PER_QUERY = max(int(os.environ.get("CJ_PAGES_PER_QUERY", "1")), 1)
REQUEST_DELAY_SEC = float(os.environ.get("CJ_REQUEST_DELAY_SEC", "1.25"))

SEARCH_QUERIES = [
    None,  # General catalog pass
    "christmas",
    "gift",
    "electronics",
    "home",
    "beauty",
    "fashion",
    "shoes",
    "pet",
    "car",
]


def http_json(method, url, payload=None, headers=None, retries=3):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {
        "Content-Type": "application/json",
        "User-Agent": "TAVUNELO-Sync/2.0",
    }
    if headers:
        req_headers.update(headers)

    last_err = None
    for attempt in range(1, retries + 1):
        req = request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw)
        except (error.HTTPError, error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = exc
            if isinstance(exc, error.HTTPError):
                body = exc.read().decode("utf-8", errors="ignore")
                msg = f"HTTP {exc.code} on {url}: {body[:300]}"
                if exc.code in (401, 403):
                    raise RuntimeError(msg)
            else:
                msg = f"Network/parse error on {url}: {exc}"
            if attempt < retries:
                time.sleep(attempt * 2.0)
            else:
                raise RuntimeError(msg) from last_err


def get_access_token():
    res = http_json(
        "POST",
        f"{BASE_URL}/authentication/getAccessToken",
        {"apiKey": API_KEY},
    )
    token = (res.get("data") or {}).get("accessToken")
    if not res.get("result") or not token:
        raise RuntimeError(f"Failed to get access token: {res}")
    return token


def parse_price(raw_price):
    if raw_price is None:
        return 0.0
    if isinstance(raw_price, (int, float)):
        return round(float(raw_price), 2) if raw_price > 0 else 0.0
    s = str(raw_price).replace("$", "").strip()
    match = re.search(r"\d+(?:\.\d+)?", s)
    if not match:
        return 0.0
    try:
        return round(float(match.group(0)), 2)
    except ValueError:
        return 0.0


def extract_items(payload_data):
    if isinstance(payload_data, list):
        return payload_data
    if not isinstance(payload_data, dict):
        return []
    for key in ("list", "records", "products"):
        val = payload_data.get(key)
        if isinstance(val, list):
            return val
    content = payload_data.get("content")
    if isinstance(content, list):
        merged = []
        for block in content:
            if isinstance(block, dict) and isinstance(block.get("productList"), list):
                merged.extend(block["productList"])
        return merged
    return []


def fetch_products(token, page_num=1, page_size=20, keyword=None):
    headers = {"CJ-Access-Token": token}
    params = {
        "pageNum": str(page_num),
        "pageSize": str(page_size),
    }
    if keyword:
        params["keyWord"] = keyword
    query_str = parse.urlencode(params)
    url = f"{BASE_URL}/product/list?{query_str}"
    res = http_json("GET", url, headers=headers)
    if not res.get("result"):
        code = res.get("code")
        message = res.get("message", "Unknown CJ API error")
        print(f"WARN: product/list failed (kw={keyword}, page={page_num}, code={code}): {message}", file=sys.stderr)
        return []
    return extract_items(res.get("data"))


def map_category(raw_cat, text_blob=""):
    c = f"{raw_cat or ''} {text_blob or ''}".lower()
    if any(k in c for k in ("phone", "electron", "usb", "fan", "gadget", "audio", "cable", "led", "charger", "smart")):
        return "Electronics & Gadgets"
    if any(k in c for k in ("kitchen", "home", "mop", "clean", "cup", "storage", "mat", "cook", "decor")):
        return "Home & Kitchen"
    if any(k in c for k in ("beauty", "skin", "hair", "makeup", "health", "posture", "serum", "massage")):
        return "Beauty & Personal Care"
    if any(k in c for k in ("bag", "travel", "luggage", "backpack", "pouch")):
        return "Travel Accessories"
    if any(k in c for k in ("cloth", "shirt", "dress", "wear", "jacket", "hoodie", "pant", "apparel")):
        return "Fashion & Clothing"
    if any(k in c for k in ("shoe", "sneaker", "boot", "watch", "jewelry", "ring", "slipper")):
        return "Shoes & Accessories"
    if any(k in c for k in ("pet", "dog", "cat", "leash")):
        return "Pet Supplies"
    if any(k in c for k in ("car", "auto", "vehicle", "dash")):
        return "Automotive & Car Care"
    return "Useful Everyday Products"


def build_tags(name, raw_cat, keyword):
    tags = set()
    hay = f"{name} {raw_cat} {keyword or ''}".lower()
    if keyword:
        tags.add(keyword.lower())
    for term in ("christmas", "xmas", "holiday", "gift", "winter", "new year", "trending", "portable"):
        if term in hay:
            tags.add(term)
    if "xmas" in hay or "christmas" in hay:
        tags.update({"christmas", "holiday", "gift"})
    return sorted(tags)


def normalize_item(item, keyword, today, fallback_index):
    pid = str(
        item.get("pid")
        or item.get("id")
        or item.get("productId")
        or f"CJ-{fallback_index}"
    ).strip()
    sku = str(
        item.get("productSku")
        or item.get("sku")
        or item.get("spu")
        or pid
    ).strip()
    name = str(
        item.get("productNameEn")
        or item.get("nameEn")
        or item.get("productName")
        or ""
    ).strip()
    if not name:
        return None

    raw_price = (
        item.get("sellPrice")
        or item.get("nowPrice")
        or item.get("discountPrice")
    )
    wholesale = parse_price(raw_price)
    image = str(
        item.get("productImage")
        or item.get("bigImage")
        or item.get("image")
        or ""
    ).strip()
    raw_cat = str(
        item.get("categoryName")
        or item.get("threeCategoryName")
        or item.get("twoCategoryName")
        or item.get("oneCategoryName")
        or ""
    ).strip()

    is_ready = wholesale > 0 and bool(image)
    tags = build_tags(name, raw_cat, keyword)
    search_blob = " ".join(filter(None, [name, sku, raw_cat, " ".join(tags)]))

    return {
        "id": f"TVL-CJ-{pid[:16]}",
        "sku": sku,
        "name": name,
        "category": map_category(raw_cat, f"{name} {keyword or ''}"),
        "verified": is_ready,
        "statusLabel": "Verified CJ Lead — Checkout Ready" if is_ready else "Verification Pending",
        "supplier": "CJdropshipping",
        "supplierUrl": f"https://cjdropshipping.com/product/p-{pid}.html",
        "supplierCost": wholesale,
        "shippingCost": 4.50,
        "stock": 100 if is_ready else 0,
        "variants": ["Standard"],
        "destinations": ["US", "UK", "CA", "NG", "EU", "AU"],
        "deliveryEstimate": "7-14 business days",
        "demandEvidence": "Auto-synced live from CJdropshipping API V2.0.",
        "marketplaceSource": "CJdropshipping API",
        "supplierReliability": "Live CJ API Feed",
        "researchDate": today,
        "image": image,
        "tags": tags,
        "searchKeywords": search_blob.lower(),
        "description": f"{name} - sourced directly from CJdropshipping ({raw_cat or 'General'}).",
    }


def main():
    token = get_access_token()
    time.sleep(REQUEST_DELAY_SEC)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    catalog = {}
    queries_used = []

    for kw in SEARCH_QUERIES:
        if len(catalog) >= MAX_PRODUCTS:
            break
        queries_used.append(kw or "general")
        for page_num in range(1, PAGES_PER_QUERY + 1):
            if len(catalog) >= MAX_PRODUCTS:
                break
            raw_items = fetch_products(token, page_num=page_num, page_size=PAGE_SIZE, keyword=kw)
            time.sleep(REQUEST_DELAY_SEC)
            if not raw_items:
                break

            added_on_page = 0
            for idx, item in enumerate(raw_items):
                normalized = normalize_item(item, kw, today, len(catalog) + idx + 1)
                if not normalized:
                    continue
                key = normalized["id"]
                if key in catalog:
                    existing = catalog[key]
                    merged_tags = sorted(set(existing.get("tags", []) + normalized.get("tags", [])))
                    existing["tags"] = merged_tags
                    existing["searchKeywords"] = f"{existing.get('searchKeywords', '')} {' '.join(merged_tags)}".strip()
                    continue
                catalog[key] = normalized
                added_on_page += 1
                if len(catalog) >= MAX_PRODUCTS:
                    break

            if added_on_page == 0 and page_num > 1:
                break

    products = list(catalog.values())
    if not products:
        print("ERROR: Zero products returned from CJ API; keeping existing products.json.", file=sys.stderr)
        sys.exit(1)

    # Sort checkout-ready items first so the storefront opens strong.
    products.sort(key=lambda p: (0 if p.get("verified") else 1, p.get("name", "").lower()))

    output = {
        "source": "CJdropshipping API V2.0",
        "lastUpdated": datetime.now(timezone.utc).isoformat(),
        "queriesUsed": queries_used,
        "count": len(products),
        "products": products,
    }

    with open("products.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    ready_count = sum(1 for p in products if p.get("verified"))
    print(f"Synced {len(products)} unique products ({ready_count} checkout-ready) into products.json")


if __name__ == "__main__":
    main()
