import os
from unittest import TestCase
from unittest.mock import Mock, patch

from pydantic import ValidationError


class TwitterServiceTests(TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            "APIFY_API_TOKEN": "dummy",
            "FINNHUB_API_KEY": "dummy",
            "FRED_API_KEY": "dummy",
            "TWITTER_API_KEY": "legacy",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        from app.api.services import twitter_service
        from app.core.config import Settings

        self.service = twitter_service
        self.settings = Settings

    def client(self, **keys):
        config = self.settings(_env_file=None, **keys)
        with patch.object(self.service, "settings", config):
            return self.service.TwitterService()

    @patch("requests.get")
    def test_filter_and_sort_across_users_without_exposing_headers(self, get):
        def page(name, day):
            response = Mock(status_code=200)
            response.json.return_value = {
                "tweets": [
                    {"text": "missing author", "author": None},
                    {
                        "id": day, "text": "News",
                        "createdAt": f"Thu Apr {day} 16:49:33 +0000 2025",
                        "author": {"userName": name, "name": name, "profilePicture": ""},
                        "retweetCount": 1, "replyCount": 2, "likeCount": 3, "quoteCount": 4,
                    },
                ],
                "has_next_page": True, "next_cursor": "more",
            }
            return response

        get.side_effect = [page("alice", "10"), page("bob", "17")]
        client = self.client(BLIPBIRD_API_KEY="separate-key")
        with self.assertLogs(self.service.logger, level="DEBUG") as logs:
            rows = client.get_user_tweets(["alice", "bob"], limit=1, filters={"bob": ["news"]})
        self.assertNotIn("separate-key", str(logs.output))
        self.assertEqual([row["author"]["username"] for row in rows], ["bob"])
        self.assertEqual(get.call_count, 2)
        for call, user in zip(get.call_args_list, ("alice", "bob")):
            self.assertEqual(call.args[0], "https://api.blipbird.com/twitter/tweet/advanced_search")
            self.assertEqual(call.kwargs["params"], {"query": f"from:{user}", "queryType": "Latest"})
            self.assertEqual(call.kwargs["headers"], {"X-API-Key": "separate-key"})
            self.assertFalse(call.kwargs["allow_redirects"])

    @patch("requests.get")
    def test_legacy_config(self, get):
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = {"tweets": []}
        self.assertEqual(self.client().get_user_tweets(["alice"]), [])
        self.assertTrue(get.call_args.args[0].startswith("https://api.twitterapi.io/"))
        self.assertEqual(get.call_args.kwargs["headers"]["X-API-Key"], "legacy")

    @patch("requests.get")
    def test_new_key_alone_and_no_fallback_on_provider_error(self, get):
        del os.environ["TWITTER_API_KEY"]
        with self.assertRaises(ValidationError):
            self.client()
        client = self.client(BLIPBIRD_API_KEY="new")
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = {"status": "error", "tweets": []}
        with self.assertRaisesRegex(RuntimeError, "search"):
            client.get_user_tweets(["alice"])
        get.assert_called_once()
