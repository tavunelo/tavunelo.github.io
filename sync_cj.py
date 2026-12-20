import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from urllib import error, parse, request

API_BASE = "https://developers.cjdropshipping.com/api2.0/v1"
API_KEY = os.environ.get("CJ_API_KEY", "").strip()

if not API_KEY:
    print("ERROR: CJ_API_KEY environment variable is required.", file=sys.stderr)
    sys.exit(1)

MAX_PRODUCTS = max(1, int(os.environ.get("CJ_MAX_PRODUCTS", "250")))
PAGE_SIZE = min(max(1, int(os.environ.get("CJ_PAGE_SIZE", "50"))), 100)
PAGES_PER_QUERY = max(1, int(os.environ.get("CJ_PAGES_PER_QUERY", "2")))
DELAY_SECONDS = max(0.2, float(os.environ.get("CJ_REQUEST_DELAY_SEC", "1.25")))

SEARCH_QUERIES = [
    None,
    "christmas",
    "gift",
    "iphone",
    "phone case",
    "charger",
    "underwear",
    "socks",
    "hoodie",
    "electronics",
    "home",
    "kitchen",
    "beauty",
    "shoes",
    "pet",
    "car",
]

CATEGORY_RULES = [
    ("Electronics & Gadgets", ("iphone", "phone", "electron", "usb", "fan", "gadget", "audio", "cable", "led", "charger", "smart")),
    ("Home & Kitchen", ("kitchen", "home", "mop", "clean", "cup", "storage", "mat", "cook", "decor")),
    ("Beauty & Personal Care", ("beauty", "skin", "hair", "makeup", "health", "posture", "serum", "massage")),
    ("Travel Accessories", ("bag", "travel", "luggage", "backpack", "pouch")),
    ("Fashion & Clothing", ("underwear", "boxer", "brief", "bra", "cloth", "shirt", "dress", "wear", "jacket", "hoodie", "pant", "apparel")),
    ("Shoes & Accessories", ("shoe", "sneaker", "boot", "watch", "jewelry", "ring", "slipper", "sock")),
    ("Pet Supplies", ("pet", "dog", "cat", "leash")),
    ("Automotive & Car Care", ("car", "auto", "vehicle", "dash")),
]


def request_json(method, url, payload=None, headers=None, retries=3):
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {
        "Content-Type": "application/json",
        "User-Agent": "TAVUNELO-Sync/4.0",
    }
    if headers:
        req_headers.update(headers)

    for attempt in range(1, retries + 1):
        req = request.Request(url, data=body, headers=req_headers, method=method)
        try:
            with request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (error.HTTPError, error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if isinstance(exc, error.HTTPError):
                detail = exc.read().decode("utf-8", errors="ignore")[:300]
                msg = f"HTTP {exc.code} from {url}: {detail}"
                if exc.code in (401, 403):
                    raise RuntimeError(msg) from exc
            else:
                msg = f"Request failed for {url}: {exc}"
            if attempt == retries:
                raise RuntimeError(msg) from exc
            time.sleep(attempt * 2.0)


def fetch_token():
    data = request_json(
        "POST",
        f"{API_BASE}/authentication/getAccessToken",
        payload={"apiKey": API_KEY},
    )
    token = (data.get("data") or {}).get("accessToken")
    if not data.get("result") or not token:
        raise RuntimeError(f"CJ authentication failed: {data}")
    return token


def parse_amount(value):
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return round(float(value), 2) if value > 0 else 0.0
    match = re.search(r"\d+(?:\.\d+)?", str(value).replace("$", "").strip())
    if not match:
        return 0.0
    try:
        return round(float(match.group(0)), 2)
    except ValueError:
        return 0.0


def extract_product_rows(data_node):
    if isinstance(data_node, list):
        return data_node
    if not isinstance(data_node, dict):
        return []
    for key in ("list", "records", "products"):
        rows = data_node.get(key)
        if isinstance(rows, list):
            return rows
    content = data_node.get("content")
    if isinstance(content, list):
        rows = []
        for entry in content:
            if isinstance(entry, dict) and isinstance(entry.get("productList"), list):
                rows.extend(entry["productList"])
        return rows
    return []


def fetch_page(token, page_num, page_size, keyword=None):
    params = {"pageNum": str(page_num), "pageSize": str(page_size)}
    if keyword:
        params["keyWord"] = keyword
    url = f"{API_BASE}/product/list?{parse.urlencode(params)}"
    payload = request_json("GET", url, headers={"CJ-Access-Token": token})
    if not payload.get("result"):
        print(
            f"WARN: CJ product/list returned result=false (kw={keyword}, page={page_num}, code={payload.get('code')}, msg={payload.get('message')})",
            file=sys.stderr,
        )
        return []
    return extract_product_rows(payload.get("data"))


def classify_category(raw_category, text):
    haystack = f"{raw_category or ''} {text or ''}".lower()
    for category, keywords in CATEGORY_RULES:
        if any(k in haystack for k in keywords):
            return category
    return "Useful Everyday Products"


def collect_tags(name, raw_category, keyword):
    tags = set()
    haystack = f"{name} {raw_category} {keyword or ''}".lower()
    if keyword:
        tags.add(keyword.strip().lower())
    for term in ("christmas", "xmas", "holiday", "gift", "iphone", "underwear", "portable", "travel"):
        if term in haystack:
            tags.add(term)
    if "xmas" in haystack or "christmas" in haystack:
        tags.update({"christmas", "holiday", "gift"})
    return sorted(tags)


def normalize_product(row, keyword, sync_date, index):
    pid = str(row.get("pid") or row.get("id") or row.get("productId") or f"CJ-{index}").strip()
    sku = str(row.get("productSku") or row.get("sku") or row.get("spu") or pid).strip()
    name = str(row.get("productNameEn") or row.get("nameEn") or row.get("productName") or "").strip()
    if not name:
        return None

    cost = parse_amount(row.get("sellPrice") or row.get("nowPrice") or row.get("discountPrice"))
    image = str(row.get("productImage") or row.get("bigImage") or row.get("image") or "").strip()
    raw_category = str(
        row.get("categoryName")
        or row.get("threeCategoryName")
        or row.get("twoCategoryName")
        or row.get("oneCategoryName")
        or ""
    ).strip()

    verified = cost > 0 and bool(image)
    tags = collect_tags(name, raw_category, keyword)
    search_keywords = " ".join(part for part in (name, sku, raw_category, " ".join(tags)) if part).lower()

    return {
        "id": f"TVL-CJ-{pid[:16]}",
        "sku": sku,
        "name": name,
        "category": classify_category(raw_category, f"{name} {keyword or ''}"),
        "verified": verified,
        "statusLabel": "Verified CJ Lead — Checkout Ready" if verified else "Verification Pending",
        "supplier": "CJdropshipping",
        "supplierUrl": f"https://cjdropshipping.com/product/p-{pid}.html",
        "supplierCost": cost,
        "shippingCost": 4.50,
        "stock": 100 if verified else 0,
        "variants": ["Standard"],
        "destinations": ["US", "UK", "CA", "NG", "EU", "AU"],
        "deliveryEstimate": "7-14 business days",
        "demandEvidence": "Auto-synced live from CJdropshipping API V2.0.",
        "marketplaceSource": "CJdropshipping API",
        "supplierReliability": "Live CJ API Feed",
        "researchDate": sync_date,
        "image": image,
        "tags": tags,
        "searchKeywords": search_keywords,
        "description": f"{name} - sourced directly from CJdropshipping ({raw_category or 'General'}).",
    }


def run_sync():
    token = fetch_token()
    time.sleep(DELAY_SECONDS)

    sync_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    by_id = {}
    used_queries = []

    for keyword in SEARCH_QUERIES:
        if len(by_id) >= MAX_PRODUCTS:
            break
        used_queries.append(keyword or "general")

        for page_num in range(1, PAGES_PER_QUERY + 1):
            if len(by_id) >= MAX_PRODUCTS:
                break
            rows = fetch_page(token, page_num=page_num, page_size=PAGE_SIZE, keyword=keyword)
            time.sleep(DELAY_SECONDS)
            if not rows:
                break

            new_on_page = 0
            for offset, row in enumerate(rows):
                item = normalize_product(row, keyword, sync_date, len(by_id) + offset + 1)
                if not item:
                    continue
                key = item["id"]
                if key in by_id:
                    existing = by_id[key]
                    merged_tags = sorted(set(existing.get("tags", []) + item.get("tags", [])))
                    existing["tags"] = merged_tags
                    existing["searchKeywords"] = f"{existing.get('searchKeywords', '')} {' '.join(merged_tags)}".strip()
                    continue
                by_id[key] = item
                new_on_page += 1
                if len(by_id) >= MAX_PRODUCTS:
                    break

            if new_on_page == 0 and page_num > 1:
                break

    products = list(by_id.values())
    if not products:
        print("ERROR: No products returned from CJ API; existing products.json left untouched.", file=sys.stderr)
        sys.exit(1)

    products.sort(key=lambda p: (0 if p.get("verified") else 1, p.get("name", "").lower()))

    document = {
        "source": "CJdropshipping API V2.0",
        "lastUpdated": datetime.now(timezone.utc).isoformat(),
        "queriesUsed": used_queries,
        "count": len(products),
        "products": products,
    }

    with open("products.json", "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2)

    ready = sum(1 for p in products if p.get("verified"))
    print(f"Synced {len(products)} unique products ({ready} checkout-ready) into products.json")


if __name__ == "__main__":
    run_sync()
