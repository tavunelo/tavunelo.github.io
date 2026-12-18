import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

PRODUCTS_FILE = "products.json"

# Baseline curated TAVUNELO catalogue (preserved on every scan)
BASE_PRODUCTS = [
    {
        "id": "TVL-CJ-166959",
        "sku": "TVL-FAN-01",
        "name": "USB Handheld Mini Foldable Fan (5-Speed LED Display)",
        "category": "Electronics & Gadgets",
        "verified": True,
        "statusLabel": "Verified CJ Lead — Checkout Ready",
        "supplier": "CJdropshipping",
        "supplierUrl": "https://cjdropshipping.com/product/usb-handheld-mini-fan-foldable-portable-neck-hanging-fans-5-speed-usb-rechargeable-fan-with-display-screen-p-1669594923043139584.html",
        "supplierCost": 4.85,
        "shippingCost": 4.10,
        "stock": 340,
        "variants": ["White", "Midnight Navy", "Blush Pink"],
        "destinations": ["US", "UK", "CA", "NG", "EU", "AU"],
        "deliveryEstimate": "6–12 business days",
        "demandEvidence": "Direct CJdropshipping lead #1669594923043139584.",
        "marketplaceSource": "CJdropshipping",
        "supplierReliability": "Verified CJ Warehouse SKU",
        "researchDate": "2026-12-18",
        "image": "",
        "description": "Compact 90-degree foldable USB-C rechargeable personal fan with LED display."
    },
    {
        "id": "TVL-CJ-177425",
        "sku": "TVL-FAN-02",
        "name": "180° Folding Hanging Neck & Desktop Turbo Mini Fan",
        "category": "Outdoor & Lifestyle",
        "verified": True,
        "statusLabel": "Verified CJ Lead — Checkout Ready",
        "supplier": "CJdropshipping",
        "supplierUrl": "https://cjdropshipping.com/product/hanging-neck-outdoor-180-degree-folding-desktop-mini-fan-hand-held-folding-high-speed-powerful-turbo-fan-p-1774256177698840576.html",
        "supplierCost": 5.40,
        "shippingCost": 4.35,
        "stock": 215,
        "variants": ["Arctic White", "Slate Grey"],
        "destinations": ["US", "UK", "CA", "NG", "EU", "AU"],
        "deliveryEstimate": "7–13 business days",
        "demandEvidence": "Direct CJdropshipping lead #1774256177698840576.",
        "marketplaceSource": "CJdropshipping",
        "supplierReliability": "Verified CJ Warehouse SKU",
        "researchDate": "2026-12-18",
        "image": "",
        "description": "Hands-free 180-degree articulating turbo fan for neck, desk, or handheld use."
    },
    {
        "id": "TVL-CJ-240626",
        "sku": "TVL-FAN-03",
        "name": "High-Speed Stepless Control Outdoor Jet Turbo Fan",
        "category": "Electronics & Gadgets",
        "verified": True,
        "statusLabel": "Verified CJ Lead — Checkout Ready",
        "supplier": "CJdropshipping",
        "supplierUrl": "https://cjdropshipping.com/product/handheld-violent-fan-high-speed-stepless-speed-control-outdoor-usb-fan-p-2406260404091616900.html",
        "supplierCost": 9.20,
        "shippingCost": 5.10,
        "stock": 128,
        "variants": ["Titanium Grey", "Matte Black"],
        "destinations": ["US", "UK", "CA", "NG", "EU", "AU"],
        "deliveryEstimate": "7–14 business days",
        "demandEvidence": "Direct CJdropshipping lead #2406260404091616900.",
        "marketplaceSource": "CJdropshipping",
        "supplierReliability": "Verified CJ Warehouse SKU",
        "researchDate": "2026-12-18",
        "image": "",
        "description": "Brushless high-velocity pocket air duster and personal cooling fan."
    }
]

def fetch_google_trends(geo="US", limit=5):
    url = f"https://trends.google.com/trending/rss?geo={geo}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    items = []
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        for item in root.findall("./channel/item")[:limit]:
            title = item.findtext("title")
            if title:
                items.append({
                    "id": f"TVL-TREND-{geo}-{abs(hash(title)) % 100000}",
                    "sku": f"TRD-{geo}-{len(items)+1:02d}",
                    "name": f"Trending Lead: {title.strip()}",
                    "category": "Useful Everyday Products",
                    "verified": False,
                    "statusLabel": "Unverified — Auto-Scanned Trend Signal",
                    "supplier": "Pending Supplier Verification",
                    "supplierUrl": "https://cjdropshipping.com",
                    "supplierCost": 0.0,
                    "shippingCost": 0.0,
                    "stock": 0,
                    "variants": ["Standard"],
                    "destinations": ["US", "UK", "CA", "NG", "EU", "AU"],
                    "deliveryEstimate": "Unverified",
                    "demandEvidence": f"Detected in Google Trends ({geo}) RSS feed.",
                    "marketplaceSource": f"Google Trends RSS ({geo})",
                    "supplierReliability": "Unverified — Awaiting supplier sourcing",
                    "researchDate": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    "image": "",
                    "description": f"Live search trend detected in {geo}. Review supplier availability and pricing before activating."
                })
    except Exception as e:
        print(f"Trend fetch skipped for {geo}: {e}")
    return items

def main():
    trends = fetch_google_trends("US", 4) + fetch_google_trends("NG", 2)
    payload = {
        "lastUpdated": datetime.now(timezone.utc).isoformat(),
        "totalProducts": len(BASE_PRODUCTS) + len(trends),
        "products": BASE_PRODUCTS + trends
    }
    with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"Saved {payload['totalProducts']} entries to {PRODUCTS_FILE}")

if __name__ == "__main__":
    main()
