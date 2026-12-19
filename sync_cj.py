import json
import os
import sys
import time
from datetime import datetime, timezone
from urllib import request, error

BASE_URL = "https://developers.cjdropshipping.com/api2.0/v1"
API_KEY = os.environ.get("CJ_API_KEY", "").strip()

if not API_KEY:
    print("ERROR: CJ_API_KEY secret is missing.", file=sys.stderr)
    sys.exit(1)


def http_json(method, url, payload=None, headers=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"HTTP {e.code} on {url}: {body[:400]}")


def get_access_token():
    res = http_json("POST", f"{BASE_URL}/authentication/getAccessToken", {"apiKey": API_KEY})
    if not res.get("result") or not res.get("data", {}).get("accessToken"):
        raise RuntimeError(f"Failed to get access token: {res}")
    return res["data"]["accessToken"]


def parse_price(raw_price):
    if raw_price is None:
        return 0.0
    s = str(raw_price).replace("$", "").strip()
    if "--" in s:
        s = s.split("--")[0].strip()
    elif "-" in s:
        s = s.split("-")[0].strip()
    try:
        return round(float(s), 2)
    except ValueError:
        return 0.0


def fetch_products(token, page_size=12):
    headers = {"CJ-Access-Token": token}
    url = f"{BASE_URL}/product/list?pageNum=1&pageSize={page_size}"
    res = http_json("GET", url, headers=headers)
    if not res.get("result"):
        raise RuntimeError(f"Product list request failed: {res}")
    return res.get("data", {}).get("list", [])


def map_category(raw_cat):
    c = (raw_cat or "").lower()
    if any(k in c for k in ["phone", "electron", "usb", "fan", "gadget", "audio", "cable", "led"]):
        return "Electronics & Gadgets"
    if any(k in c for k in ["kitchen", "home", "mop", "clean", "cup", "storage"]):
        return "Home & Kitchen"
    if any(k in c for k in ["beauty", "skin", "hair", "makeup", "health", "posture"]):
        return "Beauty & Personal Care"
    if any(k in c for k in ["bag", "travel", "luggage"]):
        return "Travel Accessories"
    if any(k in c for k in ["cloth", "shirt", "dress", "wear", "jacket"]):
        return "Fashion & Clothing"
    if any(k in c for k in ["shoe", "sneaker", "boot", "watch", "jewelry"]):
        return "Shoes & Accessories"
    if any(k in c for k in ["pet", "dog", "cat"]):
        return "Pet Supplies"
    if any(k in c for k in ["car", "auto"]):
        return "Automotive & Car Care"
    return "Useful Everyday Products"


def main():
    token = get_access_token()
    time.sleep(1.1)  # Respect CJ API rate limit (1 req/sec)
    raw_items = fetch_products(token, page_size=12)

    normalized = []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for idx, item in enumerate(raw_items):
        pid = str(item.get("pid") or f"CJ-{idx+1}")
        sku = str(item.get("productSku") or pid)
        name = str(item.get("productNameEn") or item.get("productName") or "").strip()
        if not name:
            continue

        wholesale = parse_price(item.get("sellPrice"))
        image = str(item.get("productImage") or "").strip()
        raw_cat = str(item.get("categoryName") or "")
        is_ready = wholesale > 0 and bool(image)

        normalized.append({
            "id": f"TVL-CJ-{pid[:10]}",
            "sku": sku,
            "name": name,
            "category": map_category(raw_cat),
            "verified": is_ready,
            "statusLabel": "Verified CJ Lead — Checkout Ready" if is_ready else "Verification Pending",
            "supplier": "CJdropshipping",
            "supplierUrl": f"https://cjdropshipping.com/product/p-{pid}.html",
            "supplierCost": wholesale,
            "shippingCost": 4.50,
            "stock": 100 if is_ready else 0,
            "variants": ["Standard"],
            "destinations": ["US", "UK", "CA", "NG", "EU", "AU"],
            "deliveryEstimate": "7–14 business days",
            "demandEvidence": "Auto-synced live from CJdropshipping API V2.0.",
            "marketplaceSource": "CJdropshipping API",
            "supplierReliability": "Live CJ API Feed",
            "researchDate": today,
            "image": image,
            "description": f"{name} — sourced directly from CJdropshipping ({raw_cat or 'General'})."
        })

    output = {
        "source": "CJdropshipping API V2.0",
        "lastUpdated": datetime.now(timezone.utc).isoformat(),
        "products": normalized
    }

    with open("products.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Synced {len(normalized)} products into products.json")


if __name__ == "__main__":
    main()
