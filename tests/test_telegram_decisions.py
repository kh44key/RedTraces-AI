"""Local decision tests. Never sign in or send requests to Telegram."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock

if __file__ != "<stdin>":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "docker/collectors"), str(root / "redtraces-core/common")]

from telegram_decisions import (
    allowed_handles,
    monitored_limit,
    predict,
    summarize,
    verify_or_join,
)
from telegram_forward import forward_evidence


class PolicyTests(unittest.TestCase):
    def test_monitor_ceiling_is_separate_from_sample_size(self):
        self.assertEqual(monitored_limit("500"), 500)
        self.assertEqual(monitored_limit("501"), 500)
        self.assertEqual(monitored_limit("40"), 40)
        self.assertEqual(monitored_limit("0"), 0)
        self.assertEqual(monitored_limit(None), 20)
        self.assertEqual(monitored_limit("invalid"), 20)

    def test_allowlist(self):
        config = (
            "@CTInews,https://t.me/ctinews,not a handle,example.invalid,abc,+invite,t.me/+hidden"
        )
        self.assertEqual(allowed_handles(config), {"ctinews"})

    def test_threshold_includes_every_sampled_post(self):
        both = [(True, "relevant")]
        low = [(True, "low_relevance")]
        self.assertTrue(summarize(both * 7 + low * 13)["qualified"])
        self.assertFalse(summarize(both * 6 + low * 14)["qualified"])
        self.assertFalse(summarize(both * 6 + [(True, "not_evaluated")] * 14)["qualified"])
        self.assertFalse(summarize(both * 4)["qualified"])
        self.assertFalse(summarize(both * 2 + low * 3)["qualified"])
        self.assertFalse(summarize(both * 19 + [(True, "unavailable")])["qualified"])
        self.assertFalse(summarize([(False, "relevant")] * 20)["qualified"])
        self.assertFalse(summarize([])["qualified"])

    def test_forward_header_only(self):
        self.assertEqual(forward_evidence(Obj(forwards=87)), {})
        visible = Obj(from_id=Obj(channel_id=17), channel_post=6, from_name="hidden")
        result = forward_evidence(Obj(fwd_from=visible))["forward_origin"]
        self.assertEqual((result["channel_id"], result["message_id"]), ("17", 6))
        self.assertFalse(result["complete_chain_known"])
        self.assertNotIn("from_name", result)
        for peer in (None, Obj(user_id=5), Obj(channel_id=-6), Obj(channel_id=True)):
            hidden = Obj(from_id=peer, channel_post=8, from_name="private")
            result = forward_evidence(Obj(fwd_from=hidden))["forward_origin"]
            self.assertEqual(result["status"], "hidden_or_unavailable")
            self.assertIsNone(result["channel_id"])
            self.assertIsNone(result["message_id"])
            self.assertNotIn("private", str(result))


class MembershipTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_new_member(self):
        result = {"qualified": True}
        verify = AsyncMock(side_effect=[False, True])
        join = AsyncMock()
        self.assertTrue(await verify_or_join(result, True, False, True, verify, join))
        self.assertTrue(result["member_verified"] and result["joined_now"])
        self.assertEqual(verify.await_count, 2)
        join.assert_awaited_once()

    async def test_pending_never_reports_success(self):
        result = {"qualified": True}
        verify = AsyncMock(return_value=False)
        join = AsyncMock()
        self.assertFalse(await verify_or_join(result, True, False, True, verify, join))
        self.assertFalse(result["joined_now"] or result["member_verified"])
        self.assertEqual(result["state"], "Needs review")
        join.assert_awaited_once()

    async def test_protected_decisions(self):
        for requested, approved, capacity in [
            (False, True, True),
            (True, False, True),
            (True, True, False),
        ]:
            join = AsyncMock()
            result = {"qualified": approved}
            self.assertFalse(
                await verify_or_join(
                    result, requested, False, capacity, AsyncMock(return_value=False), join
                )
            )
            join.assert_not_awaited()
            self.assertFalse(result["joined_now"])

    async def test_existing_member_refresh(self):
        join = AsyncMock()
        result = {"qualified": True}
        self.assertTrue(
            await verify_or_join(result, True, True, False, AsyncMock(return_value=True), join)
        )
        self.assertFalse(result["joined_now"])
        self.assertTrue(result["member_verified"])
        join.assert_not_awaited()

    async def test_local_classifier_responses(self):
        text = "Security researchers released a vulnerability advisory."
        good = dict(
            available=True, label="relevant", margin=0.2, model="Social v4 · SecureBERT ensemble"
        )
        response = Mock()
        client = Obj(post=AsyncMock(return_value=response))
        self.assertEqual(await predict(client, "hi"), "not_evaluated")
        client.post.assert_not_awaited()
        response.json.return_value = good
        self.assertEqual(await predict(client, text), "relevant")
        self.assertEqual(
            client.post.await_args.args[0], "http://redtraces-api:8000/api/ai/classify"
        )
        for changed in (
            dict(available=False),
            dict(model="LinearSVC"),
            dict(margin=float("nan")),
            dict(margin=-0.1),
            dict(margin=True),
            dict(label="unexpected"),
        ):
            response.json.return_value = {**good, **changed}
            self.assertEqual(await predict(client, text), "unavailable")


if __name__ == "__main__":
    unittest.main()
