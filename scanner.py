import json
import os
from datetime import datetime, timezone
import urllib.request

AUTH_URL = "https://developers.cjdropshipping.com/api2.0/v1/authentication/getAccessToken"
LIST_URL = "https://developers.cjdropshipping.com/api2.0/v1/product/list"
OUTPUT_FILE = "products.json"


def post_json(url: str, payload: dict, token: str | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["CJ-Access-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_existing_products(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("products"), list):
            return data["products"]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def fetch_cj_products(api_key: str, page_size: int = 12) -> list[dict]:
    auth = post_json(AUTH_URL, {"apiKey": api_key})
    token = (auth.get("data") or {}).get("accessToken")
    if not token:
        raise RuntimeError(f"CJ auth failed: {auth.get('message') or auth}")

    listing = post_json(
        LIST_URL,
        {"pageNum": 1, "pageSize": page_size},
        token=token,
    )
    records = ((listing.get("data") or {}).get("list")) or []
    products = []

    for item in records:
        raw_price = item.get("sellPrice") or item.get("productPrice")
        try:
            wholesale = float(raw_price)
        except (TypeError, ValueError):
            wholesale = 0.0

        image = (item.get("productImage") or "").strip()
        title = (item.get("productNameEn") or item.get("productName") or "").strip()
        sku = (item.get("productSku") or item.get("pid") or "").strip()
        if not title or not sku:
            continue

        verified = wholesale > 0 and bool(image)
        retail_price = round(wholesale * 2.0, 2) if verified else 0.0

        products.append({
            "id": sku,
            "title": title,
            "image": image,
            "price": retail_price,
            "price_label": f"${retail_price:.2f}" if verified else "Price Pending",
            "wholesale_cost": wholesale,
            "status": "Verified & In Stock" if verified else "Verification Pending",
            "source": "cjdropshipping_api",
        })

    return products


def main() -> None:
    api_key = os.environ.get("CJ_API_KEY", "").strip()
    existing = load_existing_products(OUTPUT_FILE)

    synced_products = existing
    source_mode = "preserved_existing"

    if api_key:
        try:
            fetched = fetch_cj_products(api_key)
            if fetched:
                synced_products = fetched
                source_mode = "cj_api"
        except Exception as exc:
            print(f"CJ API sync skipped ({exc}); keeping existing catalog.")

    payload = {
        "synced_at": datetime.now(timezone.utc).isoformat(),
        "source": source_mode,
        "products": synced_products,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Wrote {len(synced_products)} products ({source_mode}).")


if __name__ == "__main__":
    main()
