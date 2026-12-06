from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from io import BytesIO

from app.core.config import Settings
from app.domain.ai import AIError, GroundedAnswer
from app.infrastructure.llm.gateway import LLMGateway, retry_delay


class ProviderLimitTests(unittest.TestCase):
    def test_retry_after_is_bounded_and_optional(self):
        for raw, expected in (("90", 90), ("0", 1), ("2.5", 3), ("-1", None), ("nan", None), ("invalid", None), ("999999999", None)):
            with self.subTest(raw=raw):
                self.assertEqual(retry_delay({"Retry-After": raw}), expected)
        self.assertIsNone(retry_delay(None))

    def test_rate_limit_uses_provider_wait_without_exposing_provider_body(self):
        with TemporaryDirectory() as directory:
            settings = Settings(_env_file=None, ai_provider="groq", ai_api_key="fixture-key", ai_usage_db=Path(directory)/"usage.sqlite3")
            model = LLMGateway(settings)
            headers = Message(); headers["Retry-After"] = "90"
            opener = Mock()
            opener.open.side_effect = HTTPError(model.base_url, 429, "Too Many Requests", headers, BytesIO(b"private user input must not be exposed"))
            with patch("app.infrastructure.llm.gateway.build_opener", return_value=opener):
                with self.assertRaises(AIError) as caught:
                    model._generate([{"role": "user", "content": "synthetic"}], GroundedAnswer)
            self.assertEqual(caught.exception.code, "ai_provider_limit")
            self.assertEqual(caught.exception.retry_after, 90)
            self.assertIn("1 мин. 30 сек.", str(caught.exception))
            self.assertNotIn("private user", str(caught.exception))
