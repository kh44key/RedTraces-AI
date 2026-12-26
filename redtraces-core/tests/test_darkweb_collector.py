"""Tests for the dark-web collector's fetch, parse, and insert pipeline."""

from __future__ import annotations

import unittest
import tempfile
from pathlib import Path
from requests import Response
from unittest.mock import AsyncMock, Mock, patch

from collectors.darkweb_collector import (
    DarkWebAdapter,
    PageMetadataAdapter,
    configured_targets,
    fetch_with_retry,
    process_target,
)


class MockAdapter(DarkWebAdapter):
    def parse(self, html: str) -> list[dict]:
        if html != "<html>mock forum</html>":
            return []
        return [
            {
                "body": "Example post body",
                "author": "researcher",
                "url": "/thread/42#post-7",
                "posted_at": "2026-07-28T12:00:00Z",
                "forum_name": "Mock Forum",
                "thread_title": "Example thread",
            }
        ]


class ProcessTargetTest(unittest.IsolatedAsyncioTestCase):
    async def test_mocked_response_is_parsed_and_inserted(self) -> None:
        response = Response()
        response.status_code = 200
        response._content = b"<html>mock forum</html>"
        response._content_consumed = True
        response.headers["Content-Type"] = "text/html"
        http_session = Mock()
        http_session.get.return_value = response
        insert = AsyncMock(return_value=True)

        with patch.dict(
            "os.environ",
            {
                "DARKWEB_RETRY_ATTEMPTS": "1",
                "DARKWEB_REQUEST_TIMEOUT_SECONDS": "5",
            },
        ):
            inserted = await process_target(
                http_session,
                "http://examplemockaddress.onion/forum/",
                MockAdapter(),
                insert,
            )

        self.assertEqual(inserted, 1)
        http_session.get.assert_called_once_with(
            "http://examplemockaddress.onion/forum/", timeout=5.0, allow_redirects=False, stream=True
        )
        insert.assert_awaited_once()
        source, target, post = insert.await_args.args
        self.assertEqual(source, "examplemockaddress.onion")
        self.assertEqual(target, "http://examplemockaddress.onion/forum/")
        self.assertEqual(post["body"], "Example post body")
        self.assertEqual(post["thread_title"], "Example thread")


class ApprovedPagesTest(unittest.TestCase):
    def test_refresh_and_allowlist(self):
        sample = "http://" + "a" * 56 + ".onion/"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            with patch.dict("os.environ", {"DARKWEB_TARGETS": sample, "DARKWEB_APPROVED_FILE": str(path)}):
                self.assertEqual(configured_targets(), [sample])
                path.write_text("DARKWEB_EXTRA_TARGETS=" + ",".join([
                    sample, sample + "news", sample + "?auth=value", sample + "../file",
                    "https://invalid.example", sample.replace("http://", "http://user@")]))
                self.assertEqual(configured_targets(), [sample, sample + "news"])

    def test_refuse_redirect_binary_and_oversize(self):
        for status, mime, body in [(302, "text/html", b""), (200, "application/octet-stream", b"raw"),
                                   (200, "text/html", b"x" * 2000001)]:
            response = Response()
            response.status_code = status
            response.headers["Content-Type"] = mime
            response._content = body
            response._content_consumed = True
            client = Mock()
            client.get.return_value = response
            with self.assertRaises(ValueError):
                fetch_with_retry(client, "http://invalid.example/")
            self.assertFalse(client.get.call_args.kwargs["allow_redirects"])


class PageMetadataAdapterTest(unittest.TestCase):
    def test_extracts_visible_landing_page_text_without_script_content(self) -> None:
        adapter = PageMetadataAdapter("research-source.onion")

        posts = adapter.parse(
            "<html><head><title>Threat bulletin</title><script>ignore me</script>"
            "</head><body><h1>Ransomware update</h1><p>C2: node[.]example</p>"
            "</body></html>"
        )

        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["thread_title"], "Threat bulletin")
        self.assertIn("Ransomware update", posts[0]["body"])
        self.assertNotIn("ignore me", posts[0]["body"])


if __name__ == "__main__":
    unittest.main()
