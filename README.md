# Home Depot Penny Finds

A small Streamlit app that displays current community-reported Home Depot penny ($0.01) items with direct Home Depot links.

## What changed

This version intentionally does **not** require a ZIP code, store lookup, manual SKU input, or keyword search. It reads the public PennyCentral penny list, caches it for five minutes, and displays the current item feed.

Penny prices are store-specific and community reports are leads, not checkout guarantees.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Streamlit Community Cloud

Push the files to GitHub, point Streamlit Community Cloud at `app.py`, and deploy. No secrets are required.
