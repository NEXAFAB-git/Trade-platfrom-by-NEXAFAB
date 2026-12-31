from __future__ import annotations

import unittest

from .provider_registry import (
    is_provider_active,
    list_provider_statuses,
    select_trade_statistics_provider,
    select_trade_statistics_providers,
)


class ProviderRegistryTests(unittest.TestCase):
    def test_un_comtrade_is_blocked_without_written_permission_reference(self):
        env = {
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED": "true",
            "UN_COMTRADE_API_KEY": "test-key",
        }
        self.assertFalse(is_provider_active("un_comtrade", env))
        self.assertIsNone(select_trade_statistics_provider(environ=env))

    def test_un_comtrade_requires_explicit_enablement_and_permission_reference(self):
        approved_env = {
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED": "true",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE": "legal-review-record-2026-001",
            "UN_COMTRADE_API_KEY": "test-key",
        }
        self.assertTrue(is_provider_active("un_comtrade", approved_env))
        selected = select_trade_statistics_provider(
            environ=approved_env,
            filters={"reporter_code":586,"partner_code":756,"period_frequency":"annual"},
        )
        self.assertEqual(selected["code"], "un_comtrade")
        self.assertEqual(selected["state"], "active_after_recorded_review")

    def test_permission_reference_alone_does_not_enable_provider(self):
        env = {
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE": "legal-review-record-2026-001",
            "UN_COMTRADE_API_KEY": "test-key",
        }
        self.assertFalse(is_provider_active("un_comtrade", env))

    def test_hmrc_only_routes_uk_reporter_monthly_searches(self):
        env = {
            "IMPEX_PROVIDER_HMRC_ENABLED": "true",
            "IMPEX_PROVIDER_HMRC_DATA_USE_EVIDENCE": "ogl-review-2026-01",
        }
        selected = select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": 826, "partner_code": 756, "period_frequency": "monthly"},
        )
        self.assertEqual(selected["code"], "hmrc_uk_trade_info")
        self.assertIsNone(select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": 840, "partner_code": 756, "period_frequency": "monthly"},
        ))
        self.assertIsNone(select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": 826, "partner_code": 756, "period_frequency": "annual"},
        ))

    def test_eurostat_only_routes_monthly_eu_reporter_iso_searches(self):
        env = {
            "IMPEX_PROVIDER_EUROSTAT_ENABLED": "true",
            "IMPEX_PROVIDER_EUROSTAT_DATA_USE_EVIDENCE": "eu-dataset-review-2026-01",
        }
        selected = select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": "DE", "partner_code": "PK", "period_frequency": "monthly"},
        )
        self.assertEqual(selected["code"], "eurostat_comext")
        self.assertIsNone(select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": "US", "partner_code": "PK", "period_frequency": "monthly"},
        ))
        self.assertIsNone(select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": "DE", "partner_code": "PK", "period_frequency": "annual"},
        ))
        self.assertIsNone(select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": 276, "partner_code": 586, "period_frequency": "monthly"},
        ))

    def test_census_only_routes_us_monthly_searches_with_four_digit_source_code_and_key(self):
        env = {
            "US_CENSUS_API_KEY": "test-key",
            "IMPEX_PROVIDER_US_CENSUS_ENABLED": "true",
            "IMPEX_PROVIDER_US_CENSUS_DATA_USE_EVIDENCE": "census-terms-review-2026-01",
        }
        selected = select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": 842, "partner_code": "1220", "period_frequency": "monthly"},
        )
        self.assertEqual(selected["code"], "us_census_trade")
        self.assertIsNone(select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": 842, "partner_code": 756, "period_frequency": "monthly"},
        ))
        self.assertIsNone(select_trade_statistics_provider(
            environ=env,
            filters={"reporter_code": 842, "partner_code": "1220", "period_frequency": "annual"},
        ))

    def test_all_eligible_returns_every_compatible_enabled_provider(self):
        env = {
            "IMPEX_PROVIDER_HMRC_ENABLED": "true",
            "IMPEX_PROVIDER_HMRC_DATA_USE_EVIDENCE": "hmrc-review-2026-01",
            "IMPEX_PROVIDER_EUROSTAT_ENABLED": "true",
            "IMPEX_PROVIDER_EUROSTAT_DATA_USE_EVIDENCE": "eu-review-2026-01",
        }
        selected = select_trade_statistics_providers(
            environ=env,
            filters={"reporter_code":826,"partner_code":756,"period_frequency":"monthly"},
        )
        self.assertEqual([item["code"] for item in selected],["hmrc_uk_trade_info"])
        self.assertEqual(select_trade_statistics_providers(environ={},filters={
            "reporter_code":826,"partner_code":756,"period_frequency":"monthly"}),[])

    def test_unimplemented_sources_are_never_selected(self):
        env = {
            "IMPEX_PROVIDER_HMRC_ENABLED": "true",
            "IMPEX_PROVIDER_HMRC_DATA_USE_EVIDENCE": "review-1",
            "IMPEX_PROVIDER_EUROSTAT_ENABLED": "true",
            "IMPEX_PROVIDER_EUROSTAT_DATA_USE_EVIDENCE": "review-2",
            "IMPEX_PROVIDER_US_CENSUS_ENABLED": "true",
            "IMPEX_PROVIDER_US_CENSUS_DATA_USE_EVIDENCE": "review-3",
        }
        self.assertIsNone(select_trade_statistics_provider(environ=env))

    def test_explicit_selection_never_falls_back(self):
        env = {
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED": "true",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE": "legal-review-record-2026-001",
            "UN_COMTRADE_API_KEY": "test-key",
        }
        self.assertIsNone(select_trade_statistics_provider("hmrc_uk_trade_info", env))

    def test_catalog_exposes_coverage_and_never_exposes_credentials(self):
        statuses = list_provider_statuses(environ={})
        comtrade = next(item for item in statuses if item["code"] == "un_comtrade")
        self.assertIn("annual", comtrade["granularity"])
        self.assertIn("trade_direction", comtrade["capabilities"])
        self.assertNotIn("UN_COMTRADE_API_KEY", str(comtrade))
        self.assertFalse(comtrade["eligible"])

    def test_unported_fx_and_shipment_adapters_are_not_advertised_as_active(self):
        self.assertFalse(is_provider_active("frankfurter", {}))
        self.assertFalse(is_provider_active("vizion", {}))


if __name__ == "__main__":
    unittest.main()
