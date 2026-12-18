import unittest
from unittest import mock

from radar import polymarket as pm


class TestHistoriqueDesCotes(unittest.TestCase):
    def test_data_api_v2_paginee(self):
        """L'historique vient de /v2/prices-history (Data API), page par page."""
        pages = [{"data": [{"timestamp": 1, "price": 0.4}], "pagination": {"next_cursor": "c2"}},
                 {"data": [{"timestamp": 2, "price": "0.5"}], "pagination": {}}]
        calls = []

        def fake_get(base, path, params=None):
            calls.append((base, path, dict(params)))
            return pages[len(calls) - 1]

        with mock.patch.object(pm, "get", fake_get):
            self.assertEqual(pm.price_history("tok", 10, 20), [(1, 0.4), (2, 0.5)])
        self.assertEqual(calls[0][:2], (pm.DATA, "/v2/prices-history"))
        self.assertEqual(calls[0][2], {"token_id": "tok", "start": 10, "end": 20, "bucket_seconds": 3600})
        self.assertEqual(calls[1][2]["cursor"], "c2")


if __name__ == "__main__":
    unittest.main()
