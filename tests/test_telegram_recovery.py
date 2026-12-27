"""Offline regression tests. No Telegram, database, model or account needed."""

import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "scripts"), str(root / "docker/collectors")]

import telegram_channel_review as review
import telegram_member_history as history
from telegram_decisions import preserve_join_time


class RecoveryTests(unittest.TestCase):
    def test_offline_or_failing_summary_never_enqueues_history(self):
        for response in ({"online": False}, {}, ConnectionError()):
            with (
                patch.object(history, "request", side_effect=[response]) as api,
                patch.object(history, "persist") as spool,
            ):
                self.assertEqual(history.get_page("digest", 10), {"status": "offline"})
                api.assert_called_once_with("monitor-summary")
                spool.assert_not_called()

    def test_disconnect_during_request_is_not_a_channel_error(self):
        for online, expected in [(False, "offline"), (True, "timeout")]:
            with (
                patch.object(history, "session_online", side_effect=[True, online]),
                patch.object(history, "persist") as spool,
                patch.object(history.time, "time", side_effect=[0, 0, 101]),
            ):
                self.assertEqual(history.get_page("digest", 10)["status"], expected)
                spool.assert_called_once()

    def test_retries_do_not_classify_http_errors_as_permanent_failures(self):
        for error, detail in [
            (503, "Temporary Telegram connection failure."),
            (400, "Source could not be assessed (TimeoutError)."),
            (400, "Source could not be assessed (ConnectionResetError)."),
        ]:
            state = {}
            summary = {"online": True, "watched": 21, "capacity": 500, "configured": 1}
            failure = HTTPError(
                "http://fixture",
                error,
                "",
                {},
                io.BytesIO(json.dumps({"detail": detail}).encode()),
            )
            folder = MagicMock()
            folder.__truediv__.return_value.exists.return_value = False
            with (
                patch.object(review.sqlite3, "connect"),
                patch.object(
                    review, "channel_list", return_value=(["example_channel"], {})
                ),
                patch.object(
                    review, "request", side_effect=[summary, summary, failure]
                ),
                patch.object(
                    review,
                    "persist",
                    side_effect=lambda path, obj, saved=state: saved.update(obj),
                ),
                patch.object(review.time, "time", return_value=100),
                patch.object(review.time, "sleep", side_effect=InterruptedError),
                patch("builtins.print"),
                self.assertRaises(InterruptedError),
            ):
                review.run(folder, True)
            self.assertEqual(state["rows"], {})
            self.assertEqual(state["processed"], 0)
            self.assertEqual(state["wait"], 190)
            self.assertGreaterEqual(state["next_join"], 250)
            self.assertEqual(state["inflight"], review.digest("example_channel"))

    def test_real_channel_errors_and_restrictions_keep_their_own_policies(self):
        for status in (400, 403, 409, 422, 429):
            self.assertFalse(
                review.transient_failure(status, "Public channel not available.")
            )

    def test_confirmed_join_survives_recheck_without_claiming_a_second_join(self):
        initial = {
            "name": "example_channel",
            "policy": "public-cti-v1",
            "assessed_at": "2026-12-27T09:30:00Z",
            "joined_now": True,
            "member_verified": True,
            "tracked": True,
            "qualified": True,
        }
        first = dict(initial)
        preserve_join_time(first, None)
        self.assertEqual(first["first_joined_at"], initial["assessed_at"])
        for previous in (initial, first):
            later = dict(initial, joined_now=False, assessed_at="2026-12-28T08:00:00Z")
            preserve_join_time(later, previous)
            self.assertEqual(later["first_joined_at"], initial["assessed_at"])
            self.assertEqual(review.decision(later, False), "verified")
            left = dict(later, member_verified=False, tracked=False)
            left.pop("first_joined_at")
            preserve_join_time(left, later)
            self.assertEqual(left["first_joined_at"], initial["assessed_at"])
            self.assertFalse(left["member_verified"])
            self.assertFalse(history.eligible([left], {"example_channel"}))
        for previous in (
            None,
            dict(initial, member_verified=False),
            dict(initial, name="other"),
        ):
            later = dict(initial, joined_now=False)
            preserve_join_time(later, previous)
            self.assertNotIn("first_joined_at", later)
