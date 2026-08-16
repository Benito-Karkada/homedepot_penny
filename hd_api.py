"""Small unofficial Home Depot GraphQL client used by the Streamlit app.

This only requests the same product/store fields used by Home Depot's web
frontend: pricing, identifiers, fulfilment inventory, aisle/bay, and nearby
stores. Be conservative with request volume.
"""
from __future__ import annotations

import time
from typing import Any

import requests

GRAPHQL_URL = "https://apionline.homedepot.com/federation-gateway/graphql"

_PRODUCT_QUERY = r"""
query productClientOnlyProduct($itemId: String!, $storeId: String, $zipCode: String) {
  product(itemId: $itemId) {
    itemId
    dataSources
    identifiers {
      storeSkuNumber
      upcGtin13
      modelNumber
      productLabel
      brandName
    }
    pricing(storeId: $storeId) {
      value
      original
      message
      promotion {
        type
        description { shortDesc }
        percentageOff
        dollarOff
      }
    }
    fulfillment(storeId: $storeId, zipCode: $zipCode) {
      fulfillmentOptions {
        type
        fulfillable
        services {
          type
          locations {
            inventory { quantity isOutOfStock isInStore }
            storeName
            storeId
            location { aisle bay }
          }
        }
      }
    }
    details { description }
    media { images { url type } }
  }
}
"""

_SEARCH_QUERY = r"""
query searchModel($keyword: String!, $storeId: String, $pageSize: Int, $startIndex: Int, $zipCode: String) {
  searchModel(keyword: $keyword) {
    products(pageSize: $pageSize, startIndex: $startIndex) {
      itemId
      dataSources
      identifiers {
        storeSkuNumber
        upcGtin13
        modelNumber
        productLabel
        brandName
      }
      pricing(storeId: $storeId) { value original message }
      fulfillment(storeId: $storeId, zipCode: $zipCode) {
        fulfillmentOptions {
          type
          fulfillable
          services {
            type
            locations {
              inventory { quantity isOutOfStock isInStore }
              storeName
              storeId
              location { aisle bay }
            }
          }
        }
      }
    }
  }
}
"""

_STORE_QUERY = r"""
query localStoreQuery($zipCode: String, $distance: Int) {
  localStore(zipCode: $zipCode, distance: $distance) {
    nearbyStores {
      storeId
      storeName
      address { street city state postalCode }
      phone
      hours { open close isOpen }
    }
  }
}
"""


def _make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Content-Type": "application/json",
            "Origin": "https://www.homedepot.com",
            "Referer": "https://www.homedepot.com/",
            "X-Experience-Name": "general-merchandise",
        }
    )
    return s


_session = _make_session()


class HomeDepotAPIError(RuntimeError):
    pass


def _post_graphql(operation: str, variables: dict[str, Any], query: str, delay: float = 0.35) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            time.sleep(max(0.0, delay if attempt == 0 else min(2 ** attempt, 8)))
            response = _session.post(
                f"{GRAPHQL_URL}?opname={operation}",
                json={"operationName": operation, "variables": variables, "query": query},
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("errors") and not payload.get("data"):
                raise HomeDepotAPIError(str(payload["errors"][:1]))
            return payload
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 2:
                raise
    raise HomeDepotAPIError(str(last_error or "Unknown Home Depot API error"))

def find_nearby_stores(zip_code: str, distance: int = 25) -> list[dict[str, Any]]:
    payload = _post_graphql(
        "localStoreQuery",
        {"zipCode": zip_code, "distance": int(distance)},
        _STORE_QUERY,
    )
    return payload.get("data", {}).get("localStore", {}).get("nearbyStores") or []


def get_product(item_id: str, store_id: str, zip_code: str) -> dict[str, Any] | None:
    payload = _post_graphql(
        "productClientOnlyProduct",
        {"itemId": str(item_id), "storeId": str(store_id), "zipCode": zip_code},
        _PRODUCT_QUERY,
    )
    return payload.get("data", {}).get("product")


def search_products(
    keyword: str,
    store_id: str,
    zip_code: str,
    *,
    page_size: int = 24,
    start_index: int = 0,
) -> list[dict[str, Any]]:
    page_size = max(1, min(int(page_size), 48))
    payload = _post_graphql(
        "searchModel",
        {
            "keyword": keyword,
            "storeId": str(store_id),
            "zipCode": zip_code,
            "pageSize": page_size,
            "startIndex": max(0, int(start_index)),
        },
        _SEARCH_QUERY,
    )
    return payload.get("data", {}).get("searchModel", {}).get("products") or []


def extract_store_location(product: dict[str, Any], store_id: str) -> tuple[str, str, int | None, bool | None]:
    options = (product.get("fulfillment") or {}).get("fulfillmentOptions") or []
    fallback = None
    for option in options:
        for service in option.get("services") or []:
            for loc in service.get("locations") or []:
                inventory = loc.get("inventory") or {}
                location = loc.get("location") or {}
                row = (
                    str(location.get("aisle") or ""),
                    str(location.get("bay") or ""),
                    inventory.get("quantity"),
                    inventory.get("isOutOfStock"),
                )
                if fallback is None:
                    fallback = row
                if str(loc.get("storeId")) == str(store_id):
                    return row
    return fallback or ("", "", None, None)


def normalise_product(product: dict[str, Any], store_id: str) -> dict[str, Any]:
    ids = product.get("identifiers") or {}
    pricing = product.get("pricing") or {}
    aisle, bay, qty, is_out = extract_store_location(product, store_id)
    images = (product.get("media") or {}).get("images") or []
    image_url = ""
    for image in images:
        if image.get("url"):
            image_url = image["url"]
            break

    value = pricing.get("value")
    original = pricing.get("original")
    try:
        value = float(value) if value is not None else None
    except (TypeError, ValueError):
        value = None
    try:
        original = float(original) if original is not None else value
    except (TypeError, ValueError):
        original = value

    return {
        "item_id": str(product.get("itemId") or ""),
        "store_sku": str(ids.get("storeSkuNumber") or ""),
        "upc": str(ids.get("upcGtin13") or ""),
        "model": str(ids.get("modelNumber") or ""),
        "name": str(ids.get("productLabel") or "Unknown product"),
        "brand": str(ids.get("brandName") or ""),
        "price": value,
        "original_price": original,
        "aisle": aisle,
        "bay": bay,
        "quantity": qty,
        "is_out_of_stock": is_out,
        "image_url": image_url,
        "product_url": f"https://www.homedepot.com/p/{product.get('itemId')}",
    }
