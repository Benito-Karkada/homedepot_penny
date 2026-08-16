from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from penny_feed import PENNYCENTRAL_URL, fetch_penny_items, filter_by_state

st.set_page_config(
    page_title="Home Depot Penny Finds",
    page_icon="🪙",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
<style>
.block-container {padding-top: 1rem; padding-bottom: 4rem; max-width: 820px;}
[data-testid="stMetricValue"] {font-size: 1.55rem;}
.penny-card {
  border: 1px solid rgba(128,128,128,.28);
  border-radius: 16px;
  padding: 14px 16px;
  margin: 8px 0 8px 0;
}
.item-title {font-size: 1.07rem; font-weight: 700; line-height: 1.3;}
.brand {opacity:.72; font-size:.9rem; margin-bottom:3px;}
.penny {font-size: 1.55rem; font-weight: 800;}
.was {opacity:.65; text-decoration:line-through; margin-left:.4rem;}
.meta {opacity:.78; font-size:.9rem; margin-top:5px;}
.signal {font-size:.86rem; margin-top:5px;}
</style>
""",
    unsafe_allow_html=True,
)

st.title("🪙 Home Depot Penny Finds")
st.caption("Current community-reported $0.01 Home Depot items. No SKU hunting required.")

@st.cache_data(ttl=300, show_spinner=False)
def load_feed() -> list[dict]:
    return fetch_penny_items()

head_a, head_b = st.columns([2.2, 1])
with head_a:
    state = st.selectbox(
        "Reported state",
        ["ALL", "GA", "AL", "AZ", "AR", "CA", "CO", "CT", "FL", "IL", "IN", "KY", "LA", "MA", "MD", "MI", "MN", "MO", "MS", "NC", "NJ", "NY", "OH", "OK", "OR", "PA", "RI", "SC", "TN", "TX", "VA", "WA", "WI"],
        index=0,
        help="This filters community reports. A reported penny in one store does not guarantee the same price at another store.",
    )
with head_b:
    st.write("")
    st.write("")
    refresh = st.button("↻ Refresh", use_container_width=True)

if refresh:
    st.cache_data.clear()

try:
    with st.spinner("Loading current penny finds…"):
        all_items = load_feed()
except Exception as exc:
    st.error(f"Couldn’t load the live penny feed: {exc}")
    st.info("Try Refresh in a moment. The app reads the public PennyCentral penny list and does not require a Home Depot store lookup.")
    st.stop()

items = filter_by_state(all_items, state)

m1, m2 = st.columns(2)
m1.metric("Penny items", len(items))
m2.metric("Feed total", len(all_items))
st.caption(f"Loaded {datetime.now():%b %d, %Y · %I:%M %p} · Source: PennyCentral public penny list")

if not items:
    st.info(f"No current items in this feed have a {state} report. Switch to ALL to see the nationwide list.")
else:
    for item in items:
        brand = item.get("brand") or ""
        title = item.get("title") or "Home Depot item"
        original = item.get("original_price")
        was = f'<span class="was">${original:,.2f}</span>' if original else ""
        reports = item.get("reports")
        states = item.get("state_count")
        report_text = ""
        if reports is not None:
            report_text = f"{reports} report{'s' if reports != 1 else ''}"
        if states is not None:
            report_text += (" · " if report_text else "") + f"{states} state{'s' if states != 1 else ''}"

        st.markdown(
            f"""
<div class="penny-card">
  <div class="brand">{brand}</div>
  <div class="item-title">{title}</div>
  <div><span class="penny">$0.01</span>{was}</div>
  <div class="meta">SKU {item.get('sku','')} · Last seen: {item.get('last_seen') or 'recently'}</div>
  <div class="meta">{report_text}</div>
  <div class="signal">{item.get('state_signals') or ''}</div>
</div>
""",
            unsafe_allow_html=True,
        )
        st.link_button("Open at Home Depot", item["home_depot_url"], use_container_width=True)

with st.expander("About these results"):
    st.write(
        "These are community-reported penny finds, not a guarantee that every Home Depot has the item at $0.01. "
        "Penny pricing varies by store and the item may already have been pulled from the shelf."
    )
    st.link_button("Open source penny list", PENNYCENTRAL_URL)

if items:
    export = pd.DataFrame(items)
    st.download_button(
        "Download current list as CSV",
        export.to_csv(index=False).encode("utf-8"),
        file_name="home_depot_penny_items.csv",
        mime="text/csv",
        use_container_width=True,
    )
