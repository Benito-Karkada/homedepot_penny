from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Iterable
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup, Tag

PENNYCENTRAL_URL = "https://www.pennycentral.com/penny-list"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 "
        "Mobile/15E148 Safari/604.1"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
}

SKU_RE = re.compile(r"\bSKU\s+([0-9]{3,4}(?:-[0-9]{3}){1,2}|[0-9]{6,12})\b", re.I)
PRICE_RE = re.compile(r"\$0\.01\s*\$([0-9,]+(?:\.\d{2})?)")
REPORT_RE = re.compile(r"\b(\d+)\s+reports?\b", re.I)
STATE_COUNT_RE = re.compile(r"\b(\d+)\s+states?\b", re.I)
STATE_SIGNAL_RE = re.compile(r"\b([A-Z]{2})\s+(\d+)\b")


@dataclass
class PennyItem:
    title: str
    brand: str = ""
    sku: str = ""
    original_price: float | None = None
    last_seen: str = ""
    reports: int | None = None
    state_count: int | None = None
    state_signals: str = ""
    home_depot_url: str = ""
    image_url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _normalise_sku(sku: str) -> str:
    return re.sub(r"\D", "", sku or "")


def _find_item_card(heading: Tag) -> Tag | None:
    """Find the smallest ancestor that contains this heading's penny/SKU metadata."""
    node: Tag | None = heading
    best = None
    for _ in range(10):
        if node is None or node.name in {"body", "html"}:
            break
        text = " ".join(node.stripped_strings)
        unique_skus = set(SKU_RE.findall(text))
        if "$0.01" in text and len(unique_skus) == 1:
            best = node
            # Keep walking only until the card starts swallowing another product.
            parent = node.parent if isinstance(node.parent, Tag) else None
            if parent is not None:
                parent_text = " ".join(parent.stripped_strings)
                parent_skus = set(SKU_RE.findall(parent_text))
                if len(parent_skus) > 1:
                    break
        node = node.parent if isinstance(node.parent, Tag) else None
    return best


def _extract_last_seen(text: str) -> str:
    match = re.search(
        r"Last seen:\s*(Today|Yesterday|\d+\s+days?\s+ago|[A-Z][a-z]{2}\s+\d{1,2}(?:,\s*\d{4})?)",
        text,
        re.I,
    )
    return match.group(1).strip() if match else ""


def _extract_brand(card: Tag, heading: Tag) -> str:
    # PennyCentral renders brand immediately before the product title. Walk
    # backwards through short text nodes and ignore UI labels/metadata.
    ignore = {
        "fresh signal", "community", "report find", "home depot", "check amazon",
        "last seen:", "trending", "hot right now",
    }
    for prev in heading.find_all_previous(string=True, limit=12):
        value = " ".join(str(prev).split()).strip()
        low = value.lower()
        if not value or low in ignore or value.startswith("$") or value.startswith("SKU "):
            continue
        if len(value) <= 60 and not re.search(r"\d+\s+(reports?|states?)", value, re.I):
            # Don't cross out of the card.
            if card in getattr(prev, "parents", []):
                return value
    return ""


def _extract_image(card: Tag, title: str) -> str:
    images = card.find_all("img")
    for image in images:
        src = image.get("src") or image.get("data-src") or image.get("data-lazy-src") or ""
        alt = image.get("alt") or ""
        if src and (not alt or title[:30].lower() in alt.lower() or alt.lower() in title.lower()):
            return src
    for image in images:
        src = image.get("src") or image.get("data-src") or image.get("data-lazy-src") or ""
        if src:
            return src
    return ""


def _parse_items(html: str) -> list[PennyItem]:
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, PennyItem] = {}

    headings = soup.find_all(["h2", "h3", "h4"])
    for heading in headings:
        title = " ".join(heading.stripped_strings).strip()
        if not title or len(title) < 4:
            continue
        card = _find_item_card(heading)
        if card is None:
            continue

        text = " ".join(card.stripped_strings)
        sku_match = SKU_RE.search(text)
        if not sku_match:
            continue
        sku_display = sku_match.group(1)
        sku = _normalise_sku(sku_display)
        if not sku or sku in found:
            continue

        price_match = PRICE_RE.search(text)
        original_price = None
        if price_match:
            try:
                original_price = float(price_match.group(1).replace(",", ""))
            except ValueError:
                pass

        report_match = REPORT_RE.search(text)
        state_count_match = STATE_COUNT_RE.search(text)

        # State signals look like "CA 35 NY 20 ...". Keep them compact.
        state_pairs = STATE_SIGNAL_RE.findall(text)
        state_signals = " · ".join(f"{state} {count}" for state, count in state_pairs[:8])

        hd_url = ""
        for a in card.find_all("a", href=True):
            label = " ".join(a.stripped_strings).strip().lower()
            href = a.get("href", "")
            if "home depot" in label or "homedepot.com" in href.lower():
                hd_url = href
                break
        if not hd_url:
            hd_url = f"https://www.homedepot.com/s/{quote(sku)}"
        elif hd_url.startswith("/"):
            hd_url = "https://www.pennycentral.com" + hd_url

        found[sku] = PennyItem(
            title=title,
            brand=_extract_brand(card, heading),
            sku=sku_display,
            original_price=original_price,
            last_seen=_extract_last_seen(text),
            reports=int(report_match.group(1)) if report_match else None,
            state_count=int(state_count_match.group(1)) if state_count_match else None,
            state_signals=state_signals,
            home_depot_url=hd_url,
            image_url=_extract_image(card, title),
        )

    return list(found.values())


def fetch_penny_items(timeout: int = 20) -> list[dict]:
    response = requests.get(PENNYCENTRAL_URL, headers=HEADERS, timeout=timeout)
    response.raise_for_status()
    items = _parse_items(response.text)
    if not items:
        raise RuntimeError("The penny feed loaded, but no item cards could be parsed. The source page may have changed.")
    return [item.to_dict() for item in items]


def filter_by_state(items: Iterable[dict], state: str) -> list[dict]:
    state = (state or "").strip().upper()
    if not state or state == "ALL":
        return list(items)
    pattern = re.compile(rf"(?:^|\s|·){re.escape(state)}\s+\d+\b")
    return [item for item in items if pattern.search(item.get("state_signals") or "")]
