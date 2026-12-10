import importlib
import json
import unittest
from unittest.mock import patch

import requests


unsplash = importlib.import_module("modules.03_get_unsplash_photo")


def _response(status_code, payload):
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(payload).encode("utf-8")
    response.headers["Content-Type"] = "application/json"
    return response


class UnsplashFallbackTests(unittest.TestCase):
    @patch.object(unsplash, "setting", return_value="test-key")
    @patch.object(unsplash.requests, "get")
    def test_404_retries_with_accent_free_query(self, mock_get, _setting):
        mock_get.side_effect = [
            _response(404, {"errors": ["No photos found"]}),
            _response(
                200,
                {
                    "urls": {"regular": "https://images.unsplash.com/photo-example"},
                    "user": {
                        "name": "Photographer",
                        "links": {"html": "https://unsplash.com/@photographer"},
                    },
                },
            ),
        ]

        photo = unsplash.get_photo("Côte d’Ivoire")

        self.assertEqual(photo["url"], "https://images.unsplash.com/photo-example")
        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(
            mock_get.call_args_list[0].kwargs["params"]["query"],
            "Côte d’Ivoire landscape",
        )
        self.assertEqual(
            mock_get.call_args_list[1].kwargs["params"]["query"],
            "Cote d'Ivoire landscape",
        )

    @patch.object(unsplash, "setting", return_value="test-key")
    @patch.object(unsplash.requests, "get")
    def test_all_random_404s_fall_back_to_search_photos(self, mock_get, _setting):
        mock_get.side_effect = [
            *[_response(404, {"errors": ["No photos found"]}) for _ in range(6)],
            _response(
                200,
                {
                    "results": [
                        {
                            "urls": {"regular": "https://images.unsplash.com/photo-search"},
                            "user": {},
                        }
                    ]
                },
            ),
        ]

        photo = unsplash.get_photo("Côte d’Ivoire")

        self.assertEqual(photo["url"], "https://images.unsplash.com/photo-search")
        self.assertEqual(mock_get.call_count, 7)
        search_call = mock_get.call_args_list[-1]
        self.assertEqual(
            search_call.args[0],
            "https://api.unsplash.com/search/photos",
        )
        self.assertEqual(
            search_call.kwargs["params"]["query"],
            "Cote d'Ivoire landscape",
        )


if __name__ == "__main__":
    unittest.main()
