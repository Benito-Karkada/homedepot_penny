from __future__ import annotations

import re
from typing import Any, Callable, Iterable

import hd_api

PENNY_PRICE = 0.01


def parse_item_ids(text: str) -> list[str]:
    """Accept comma/space/newline separated HD item IDs, SKUs, or UPC-like numbers."""
    values = re.findall(r"\b\d{6,14}\b", text or "")
    return list(dict.fromkeys(values))


def store_label(store: dict[str, Any]) -> str:
    address = store.get("address") or {}
    city = address.get("city") or ""
    state = address.get("state") or ""
    suffix = f" — {city}, {state}".rstrip(", ") if city or state else ""
    return f"#{store.get('storeId', '?')} {store.get('storeName', 'Home Depot')}{suffix}"


def store_to_info(store: dict[str, Any]) -> dict[str, str]:
    address = store.get("address") or {}
    full_address = ", ".join(
        part
        for part in [
            str(address.get("street") or "").strip(),
            str(address.get("city") or "").strip(),
            " ".join(
                p for p in [str(address.get("state") or "").strip(), str(address.get("postalCode") or "").strip()] if p
            ),
        ]
        if part
    )
    return {
        "store_id": str(store.get("storeId") or ""),
        "store_name": str(store.get("storeName") or "Home Depot"),
        "store_address": full_address,
    }


def discover_item_ids(
    keywords: Iterable[str],
    store_id: str,
    zip_code: str,
    *,
    results_per_keyword: int = 24,
    max_ids: int = 250,
) -> tuple[list[str], list[str]]:
    ids: list[str] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for keyword in keywords:
        keyword = keyword.strip()
        if not keyword:
            continue
        try:
            products = hd_api.search_products(
                keyword,
                store_id,
                zip_code,
                page_size=results_per_keyword,
            )
        except Exception as exc:
            warnings.append(f"Search failed for '{keyword}': {exc}")
            continue
        for product in products:
            item_id = str(product.get("itemId") or "")
            if item_id and item_id not in seen:
                seen.add(item_id)
                ids.append(item_id)
                if len(ids) >= max_ids:
                    return ids, warnings
    return ids, warnings


def scan(
    item_ids: list[str],
    stores: list[dict[str, Any]],
    zip_code: str,
    *,
    max_price: float | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    total = len(item_ids) * len(stores)
    done = 0

    for item_id in item_ids:
        for store in stores:
            info = store_to_info(store)
            sid = info["store_id"]
            done += 1
            if progress:
                progress(done, total, f"Item {item_id} · Store {sid}")
            try:
                product = hd_api.get_product(item_id, sid, zip_code)
            except Exception as exc:
                warnings.append(f"{item_id} @ {sid}: {exc}")
                continue
            if not product:
                continue

            row = hd_api.normalise_product(product, sid)
            row.update(info)
            price = row.get("price")
            if price is None:
                continue
            row["is_penny"] = abs(float(price) - PENNY_PRICE) < 0.001
            row["discount_pct"] = None
            original = row.get("original_price")
            if original and original > 0 and price <= original:
                row["discount_pct"] = round((1 - price / original) * 100, 1)

            if row["is_penny"] or max_price is None or price <= max_price:
                rows.append(row)

    rows.sort(
        key=lambda r: (
            not r.get("is_penny", False),
            -(float(r.get("original_price") or 0)),
            str(r.get("store_id") or ""),
        )
    )
    return rows, warnings
