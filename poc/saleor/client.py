"""Small server-side Saleor GraphQL client for the isolated POC."""
from __future__ import annotations

import os
from typing import Any

import httpx


class SaleorError(RuntimeError):
    pass


class SaleorClient:
    def __init__(self, endpoint: str | None = None, token: str | None = None) -> None:
        self.endpoint = endpoint or os.environ.get("SALEOR_GRAPHQL_URL", "")
        self.token = token or os.environ.get("SALEOR_APP_TOKEN", "")
        if not self.endpoint:
            raise ValueError("SALEOR_GRAPHQL_URL is required")
        if not self.token:
            raise ValueError("SALEOR_APP_TOKEN is required; keep it server-side")

    def execute(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        response = httpx.post(
            self.endpoint,
            json={"query": query, "variables": variables or {}},
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=httpx.Timeout(15.0, connect=3.0),
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("errors"):
            raise SaleorError(str(payload["errors"]))
        return payload.get("data") or {}

    def create_draft_order(
        self,
        *,
        channel_id: str,
        buyer_email: str,
        lines: list[dict[str, Any]],
        impex_group_id: str,
        impex_quote_id: str,
        external_reference: str | None = None,
    ) -> dict[str, Any]:
        """Create one supplier-scoped draft order with negotiated line prices.

        Saleor's DraftOrderCreateInput supports OrderLineCreateInput.price,
        allowing the accepted quote's unit price to be passed explicitly.
        """
        mutation = """
        mutation CreateImpexDraftOrder($input: DraftOrderCreateInput!) {
          draftOrderCreate(input: $input) {
            order { id number status }
            errors { field message code }
          }
        }
        """
        data = self.execute(mutation, {"input": {
            "channelId": channel_id,
            "externalReference": external_reference or f"impex:{impex_group_id}",
            "userEmail": buyer_email,
            "lines": lines,
            "metadata": [
                {"key": "impex_trade_order_group_id", "value": impex_group_id},
                {"key": "impex_supplier_quote_id", "value": impex_quote_id},
            ],
        }})
        result = data["draftOrderCreate"]
        if result.get("errors"):
            raise SaleorError(str(result["errors"]))
        if not result.get("order"):
            raise SaleorError("Saleor returned no draft order")
        return result["order"]
