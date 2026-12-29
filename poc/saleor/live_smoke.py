"""Read-only connectivity smoke test against a disposable Saleor instance."""
from __future__ import annotations

import os

from poc.saleor.client import SaleorClient


def main() -> None:
    client = SaleorClient()
    data = client.execute("""
      query ImpexPocReadiness {
        shop { name version }
        channels(first: 5) { edges { node { id slug currencyCode isActive } } }
        products(first: 5) { edges { node { id name variants { id name } } } }
      }
    """)
    shop = data.get("shop") or {}
    print(f"Saleor reachable: {shop.get('name')} (version {shop.get('version')})")
    print(f"Channels: {len(data.get('channels', {}).get('edges', []))}")
    print(f"Products: {len(data.get('products', {}).get('edges', []))}")
    if not data.get("channels", {}).get("edges"):
        raise SystemExit("Create/activate a channel before order-flow experiments.")


if __name__ == "__main__":
    main()
