import unittest
from unittest.mock import patch

import bank_finder


class BankFinderTests(unittest.TestCase):
    @patch("bank_finder.request_json")
    def test_find_area_converts_relation_to_overpass_area_id(self, request_json):
        request_json.return_value = [
            {"osm_type": "relation", "osm_id": 123, "display_name": "Test City"}
        ]

        self.assertEqual(
            bank_finder.find_area("Test City"),
            {
                "name": "Test City",
                "id": 3_600_000_123,
                "country": "",
                "state": "",
            },
        )

    @patch("bank_finder.request_json")
    def test_find_area_rejects_non_area_results(self, request_json):
        request_json.return_value = [
            {"osm_type": "node", "osm_id": 123, "display_name": "Test Place"}
        ]

        with self.assertRaisesRegex(bank_finder.BankFinderError, "cannot be used"):
            bank_finder.find_area("Test Place")

    @patch("bank_finder.request_json")
    def test_find_area_returns_country_and_state(self, request_json):
        request_json.return_value = [
            {
                "osm_type": "relation",
                "osm_id": 123,
                "display_name": "Example City",
                "address": {"country": "Exampleland", "state": "Example State"},
            }
        ]

        area = bank_finder.find_area("Example City")

        self.assertEqual(area["country"], "Exampleland")
        self.assertEqual(area["state"], "Example State")

    @patch("bank_finder.request_json")
    def test_find_banks_falls_back_to_next_overpass_endpoint(self, request_json):
        request_json.side_effect = [
            bank_finder.BankFinderError("primary timed out"),
            {"elements": [{"type": "node", "id": 1, "tags": {"name": "Test Bank"}}]},
        ]

        banks = bank_finder.find_banks(3_600_000_123)

        self.assertEqual(len(banks), 1)
        self.assertEqual(request_json.call_count, 2)
        self.assertEqual(request_json.call_args_list[1].args[0], bank_finder.OVERPASS_URLS[1])

    @patch("bank_finder.request_json")
    def test_find_banks_reports_temporary_outage_after_all_fallbacks(self, request_json):
        request_json.side_effect = [
            bank_finder.BankFinderError("endpoint unavailable")
            for _ in bank_finder.OVERPASS_URLS
        ]

        with self.assertRaisesRegex(
            bank_finder.BankFinderError, "Please try again in a minute"
        ):
            bank_finder.find_banks(3_600_000_123)

        self.assertEqual(request_json.call_count, len(bank_finder.OVERPASS_URLS))

    def test_format_bank_uses_way_center_and_builds_address(self):
        bank = bank_finder.format_bank(
            {
                "type": "way",
                "id": 10,
                "center": {"lat": 42.1, "lon": -71.2},
                "tags": {
                    "name": "Example Bank",
                    "addr:housenumber": "4",
                    "addr:street": "Main Street",
                    "addr:city": "Exampleville",
                    "phone": "555-0100",
                },
            }
        )

        self.assertEqual(bank["address"], "4 Main Street, Exampleville")
        self.assertEqual((bank["latitude"], bank["longitude"]), (42.1, -71.2))
        self.assertEqual(bank["phone"], "555-0100")
        self.assertIn("addr:street", bank["tags"])

    def test_format_bank_uses_contact_tag_fallbacks(self):
        bank = bank_finder.format_bank(
            {
                "type": "node",
                "id": 11,
                "lat": 1.0,
                "lon": 2.0,
                "tags": {
                    "contact:phone": "555-0101",
                    "contact:email": "hello@example.org",
                    "contact:website": "https://example.org",
                },
            }
        )

        self.assertEqual(bank["phone"], "555-0101")
        self.assertEqual(bank["email"], "hello@example.org")
        self.assertEqual(bank["website"], "https://example.org")

    @patch("bank_finder.find_banks")
    @patch("bank_finder.find_area")
    def test_search_banks_adds_area_country_and_state_to_results(
        self, find_area, find_banks
    ):
        find_area.return_value = {
            "id": 3_600_000_123,
            "name": "Example City",
            "country": "Exampleland",
            "state": "Example State",
        }
        find_banks.return_value = [
            {"type": "node", "id": 1, "tags": {"name": "Example Bank"}}
        ]

        result = bank_finder.search_banks("Example City")

        self.assertEqual(result["country"], "Exampleland")
        self.assertEqual(result["state"], "Example State")
        self.assertEqual(result["banks"][0]["country"], "Exampleland")
        self.assertEqual(result["banks"][0]["state"], "Example State")
        self.assertEqual(result["banks"][0]["bank_name"], "Example Bank")


if __name__ == "__main__":
    unittest.main()
