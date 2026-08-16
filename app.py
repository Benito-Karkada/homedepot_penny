from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
import streamlit as st

import hd_api
from scanner import discover_item_ids, parse_item_ids, scan, store_label

st.set_page_config(
    page_title="Home Depot Penny Finder",
    page_icon="🪙",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
<style>
.block-container {padding-top: 1.2rem; padding-bottom: 4rem; max-width: 1100px;}
[data-testid="stMetricValue"] {font-size: 1.65rem;}
.penny-card {border: 1px solid rgba(128,128,128,.25); border-radius: 14px; padding: 14px 16px; margin: 8px 0 14px 0;}
.penny-price {font-size: 1.45rem; font-weight: 750;}
.was-price {opacity: .7; text-decoration: line-through; margin-left: .45rem;}
.small-muted {opacity: .7; font-size: .9rem;}
</style>
""",
    unsafe_allow_html=True,
)

st.title("🪙 Home Depot Penny Finder")
st.caption("Checks Home Depot's store-specific product data for items priced at $0.01.")

if "stores" not in st.session_state:
    st.session_state.stores = []
if "scan_rows" not in st.session_state:
    st.session_state.scan_rows = []
if "last_scan" not in st.session_state:
    st.session_state.last_scan = None

with st.container(border=True):
    st.subheader("1. Pick your stores")
    c1, c2, c3 = st.columns([1.2, 1, 1])
    with c1:
        zip_code = st.text_input("ZIP code", value="30052", max_chars=5)
    with c2:
        radius = st.selectbox("Radius", [10, 15, 25, 35, 50], index=2, format_func=lambda x: f"{x} miles")
    with c3:
        st.write("")
        st.write("")
        find_clicked = st.button("Find nearby stores", type="primary", use_container_width=True)

    if find_clicked:
        if not (zip_code.isdigit() and len(zip_code) == 5):
            st.error("Enter a 5-digit ZIP code.")
        else:
            with st.spinner("Finding Home Depot stores…"):
                try:
                    st.session_state.stores = hd_api.find_nearby_stores(zip_code, radius)
                except Exception as exc:
                    st.session_state.stores = []
                    st.error(f"Home Depot store lookup failed: {exc}")

    stores = st.session_state.stores
    if stores:
        options = {store_label(s): str(s.get("storeId")) for s in stores}
        selected_labels = st.multiselect(
            "Stores to scan",
            list(options.keys()),
            default=list(options.keys())[: min(5, len(options))],
            help="Start with a handful of stores. Each item × store is a separate Home Depot request.",
        )
        selected_ids = {options[label] for label in selected_labels}
        selected_stores = [s for s in stores if str(s.get("storeId")) in selected_ids]
    else:
        selected_stores = []
        st.info("Find nearby stores first.")

with st.container(border=True):
    st.subheader("2. Choose what to scan")
    mode = st.radio(
        "Candidate source",
        ["Paste item IDs", "Discover from keywords", "Upload CSV"],
        horizontal=True,
    )

    item_ids: list[str] = []
    if mode == "Paste item IDs":
        raw_ids = st.text_area(
            "Home Depot item IDs / SKUs",
            placeholder="100123456\n100987654\n…",
            height=135,
            help="Comma, space, or newline separated. The scanner accepts 6–14 digit numeric identifiers.",
        )
        item_ids = parse_item_ids(raw_ids)
        st.caption(f"{len(item_ids)} unique identifier(s) ready.")

    elif mode == "Discover from keywords":
        keyword_text = st.text_area(
            "Search terms",
            value="clearance\nMilwaukee\nRyobi\nHampton Bay\nseasonal",
            height=135,
            help="This is candidate discovery, not a complete catalogue crawl. Keep the list focused.",
        )
        result_count = st.slider("Results per search term", 8, 48, 24, 8)
        keywords = [line.strip() for line in keyword_text.replace(",", "\n").splitlines() if line.strip()]
        if st.button("Discover candidate item IDs", disabled=not selected_stores):
            with st.spinner("Searching Home Depot for candidate products…"):
                ids, warnings = discover_item_ids(
                    keywords,
                    str(selected_stores[0].get("storeId")),
                    zip_code,
                    results_per_keyword=result_count,
                    max_ids=250,
                )
            st.session_state.discovered_ids = ids
            if warnings:
                st.warning("Some searches failed; the successful ones were kept.")
            st.success(f"Discovered {len(ids)} unique candidate item IDs.")
        item_ids = st.session_state.get("discovered_ids", [])
        if item_ids:
            with st.expander(f"Show {len(item_ids)} discovered IDs"):
                st.code("\n".join(item_ids), language=None)

    else:
        upload = st.file_uploader("CSV file", type=["csv"])
        if upload is not None:
            try:
                df_upload = pd.read_csv(upload, dtype=str)
                preferred = [c for c in df_upload.columns if c.lower() in {"item_id", "itemid", "sku", "internet_number", "internet #"}]
                column = preferred[0] if preferred else st.selectbox("Column containing item IDs", list(df_upload.columns))
                item_ids = parse_item_ids("\n".join(df_upload[column].dropna().astype(str)))
                st.caption(f"{len(item_ids)} unique identifier(s) loaded from `{column}`.")
            except Exception as exc:
                st.error(f"Could not read CSV: {exc}")

with st.container(border=True):
    st.subheader("3. Scan")
    left, mid, right = st.columns([1, 1, 1.2])
    with left:
        show_low = st.toggle("Include low clearance", value=False)
    with mid:
        max_price = st.number_input("Max non-penny price", min_value=0.01, max_value=100.0, value=5.0, step=1.0, disabled=not show_low)
    with right:
        requests_planned = len(item_ids) * len(selected_stores)
        st.metric("Planned lookups", f"{requests_planned:,}")

    if requests_planned > 500:
        st.warning("That is a large live scan. Reduce the item or store count; this app intentionally caps a single scan at 500 lookups.")

    can_scan = bool(item_ids and selected_stores and requests_planned <= 500)
    scan_clicked = st.button("Scan selected stores", type="primary", use_container_width=True, disabled=not can_scan)

    if scan_clicked:
        progress_bar = st.progress(0, text="Starting scan…")
        status = st.empty()

        def update_progress(done: int, total: int, label: str) -> None:
            progress_bar.progress(done / max(total, 1), text=f"{done}/{total} · {label}")

        rows, warnings = scan(
            item_ids,
            selected_stores,
            zip_code,
            max_price=max_price if show_low else 0.01,
            progress=update_progress,
        )
        st.session_state.scan_rows = rows
        st.session_state.last_scan = datetime.now()
        progress_bar.empty()
        status.empty()
        if warnings:
            with st.expander(f"{len(warnings)} lookup warning(s)"):
                st.text("\n".join(warnings[:100]))

rows = st.session_state.scan_rows
if st.session_state.last_scan:
    st.caption(f"Last scan: {st.session_state.last_scan:%Y-%m-%d %I:%M:%S %p}")

if rows:
    pennies = [r for r in rows if r.get("is_penny")]
    low = [r for r in rows if not r.get("is_penny")]
    a, b, c = st.columns(3)
    a.metric("Penny items", len(pennies))
    b.metric("Other low-price hits", len(low))
    c.metric("Stores with penny hits", len({r["store_id"] for r in pennies}))

    if pennies:
        st.header("Penny items")
        for r in pennies:
            original = r.get("original_price")
            qty = r.get("quantity")
            loc_parts = []
            if r.get("aisle"):
                loc_parts.append(f"Aisle {r['aisle']}")
            if r.get("bay"):
                loc_parts.append(f"Bay {r['bay']}")
            location = " · ".join(loc_parts) or "Aisle/bay unavailable"
            qty_text = "?" if qty is None else str(qty)
            brand_name = " ".join(x for x in [r.get("brand", ""), r.get("name", "")] if x).strip()
            was = f'<span class="was-price">${original:,.2f}</span>' if original and original > 0.01 else ""
            st.markdown(
                f"""
<div class="penny-card">
  <div><strong>{brand_name}</strong></div>
  <div class="penny-price">$0.01 {was}</div>
  <div>{r['store_name']} · Store #{r['store_id']}</div>
  <div>{location} · Qty reported: {qty_text}</div>
  <div class="small-muted">Item {r['item_id']} · {r['store_address']}</div>
</div>
""",
                unsafe_allow_html=True,
            )
            st.link_button("Open at Home Depot", r["product_url"], use_container_width=True)
    else:
        st.info("No $0.01 matches were returned for this candidate set at the selected stores.")

    if low:
        with st.expander(f"Other low-clearance results ({len(low)})", expanded=False):
            display = pd.DataFrame(low)
            cols = [
                "name", "brand", "price", "original_price", "discount_pct", "store_name", "store_id",
                "quantity", "aisle", "bay", "item_id", "product_url",
            ]
            display = display[[c for c in cols if c in display.columns]]
            st.dataframe(display, use_container_width=True, hide_index=True)

    export = pd.DataFrame(rows)
    st.download_button(
        "Download scan results CSV",
        data=export.to_csv(index=False).encode("utf-8"),
        file_name=f"home_depot_penny_scan_{datetime.now():%Y%m%d_%H%M}.csv",
        mime="text/csv",
    )
elif st.session_state.last_scan:
    st.info("The scan completed, but Home Depot returned no matching penny/low-clearance items from that candidate set.")

st.divider()
st.caption(
    "Unofficial personal-use tool. Home Depot can change or restrict its web APIs at any time. "
    "Reported inventory can be inaccurate, and a $0.01 system price does not guarantee the store will sell the item."
)
