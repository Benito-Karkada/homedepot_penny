# Home Depot Penny Finder

A small Streamlit app that checks Home Depot's store-specific web data for products currently returning a **$0.01 price**. It also displays the original price, reported inventory, aisle/bay, and a Home Depot product link when those fields are available.

The Home Depot GraphQL query shape is based on the public `JordanSchuetz/penny-items` project, with the hard-coded Daly City stores removed and a mobile-friendly Streamlit interface added.

## Deploy on Streamlit Community Cloud

1. Create a GitHub repository and upload/push this folder.
2. Go to Streamlit Community Cloud and create a new app.
3. Select the repository, branch, and `app.py` as the entry point.
4. Deploy. No secrets are required for the current version.
5. Open the resulting `*.streamlit.app` URL on your phone. On iPhone, Safari → Share → **Add to Home Screen** if you want an app-like shortcut.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
streamlit run app.py
```

## How to use

- Enter a ZIP code and radius, then find nearby stores.
- Pick a few stores.
- Supply candidate products by pasting Home Depot item IDs/SKUs, uploading a CSV, or searching Home Depot with focused keywords.
- Run the scan. A live lookup is made for each **item × store** pair.
- The app flags an item as a penny item only when Home Depot returns a price equal to `$0.01` (within a tiny floating-point tolerance).

## Important limitations

- Keyword discovery is **candidate discovery**, not a complete Home Depot catalogue crawl. A serious scanner benefits from a maintained candidate list gathered over time.
- The app caps a single scan at 500 item/store lookups to avoid accidentally hammering Home Depot's service from a shared Streamlit host.
- Home Depot can change the GraphQL schema, headers, endpoint behaviour, or rate limits without notice.
- Store inventory is not guaranteed to be physically present or accessible.
- A `$0.01` backend price does not guarantee that a store will sell an item; penny merchandise is commonly merchandise intended for removal from the sales floor.

## Project structure

- `app.py` — Streamlit mobile UI
- `hd_api.py` — Home Depot GraphQL client
- `scanner.py` — candidate parsing/discovery and store scanning logic
- `requirements.txt` — Streamlit Cloud dependencies

## Attribution

API/query approach adapted from: https://github.com/JordanSchuetz/penny-items
