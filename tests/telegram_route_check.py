"""Run in the telegram container. Fake Telegram and database, real local AI and route."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from telethon.errors import UserNotParticipantError
from telethon.tl.functions.channels import GetParticipantRequest, JoinChannelRequest
from telethon.tl.types import ChannelParticipantSelf

with patch("mysql.connector.connect"), patch("mysql.connector.pooling.MySQLConnectionPool"):
    import telegram_collector as tg


class Session:
    def __init__(self, confirm=True, protected=False):
        self.confirm = confirm
        self.entity = SimpleNamespace(
            id=42, username="cti_fixture", broadcast=True, noforwards=protected, title="Test"
        )
        self.calls = []
        self.member = False

    async def get_entity(self, handle):
        assert handle == self.entity.username
        return self.entity

    async def iter_messages(self, entity, limit):
        assert entity is self.entity and limit == 20
        for i in range(5):
            yield SimpleNamespace(
                id=i + 1,
                date=datetime.now(timezone.utc),
                raw_text=f"Advisory {i + 1}. A ransomware attack compromised computers and encrypted files. Security researchers detected malware.",
                fwd_from=SimpleNamespace(
                    from_id=SimpleNamespace(channel_id=99), channel_post=i + 1
                ),
            )

    async def __call__(self, request):
        self.calls.append(type(request).__name__)
        if isinstance(request, GetParticipantRequest):
            if self.member:
                return SimpleNamespace(participant=MockParticipant())
            raise UserNotParticipantError(request)
        if isinstance(request, JoinChannelRequest):
            self.member = self.confirm
            return SimpleNamespace()
        raise AssertionError("Unexpected Telegram operation")


def MockParticipant():
    return ChannelParticipantSelf(user_id=100, inviter_id=101, date=datetime.now(timezone.utc))


async def run():
    tg.collector_state["status"] = "online"
    tg.CHANNELS_TO_WATCH = []
    tg.save_matched_leak = Mock(return_value=True)
    tg.get_db_connection = Mock()
    tg.remember_public_channel = Mock()
    transport = httpx.ASGITransport(app=tg.app)
    with patch.dict("os.environ", {"REDTRACES_TELEGRAM_CHANNELS": "@cti_fixture"}):
        async with httpx.AsyncClient(transport=transport, base_url="http://fixture") as client:

            async def request(handle="cti_fixture", join=True):
                return await client.post(
                    "/qualify-channel", json={"handle": handle, "join_if_relevant": join}
                )

            tg.client = Session(protected=True)
            assert (await request("unlisted_channel")).status_code == 403
            assert (await request("+invite")).status_code == 422
            assert (await request(join="true")).status_code == 422
            assert (await request()).status_code == 422
            assert tg.client.calls == []
            tg.client = Session(confirm=False)
            result = (await request()).json()
            assert (
                result["qualified"] and not result["joined_now"] and not result["member_verified"]
            )
            tg.remember_public_channel.assert_not_called()
            tg.save_matched_leak.assert_not_called()

            tg.client = Session()
            result = (await request(join=False)).json()
            assert result["qualified"] and tg.client.calls == ["GetParticipantRequest"]
            assert not result["joined_now"]
            tg.client.calls.clear()
            result = (await request()).json()
            assert tg.client.calls == [
                "GetParticipantRequest",
                "JoinChannelRequest",
                "GetParticipantRequest",
            ]
            assert (
                result["joined_now"]
                and result["member_verified"]
                and result["state"] == "Monitoring"
            )
            assert result["imported"] == tg.save_matched_leak.call_count == 5
            assert len(result["decisions"]) == 5
            assert all(
                set(v) == {"number", "context", "label", "passed", "margin"}
                and v["passed"]
                and v["margin"] >= 0
                for v in result["decisions"]
            )
            with patch.object(tg, "MONITOR_LIMIT", 500):
                tg.CHANNELS_TO_WATCH = [f"saved_{i}" for i in range(500)]
                summary = (await client.get("/monitor-summary")).json()
                assert summary["capacity"] == summary["watched"] == 500
                assert "saved_" not in str(summary)
                tg.client = Session()
                capped = (await request()).json()
                assert capped["qualified"] and not capped["joined_now"]
                assert "JoinChannelRequest" not in tg.client.calls
                assert "capacity" in capped["reason"].lower()
            page = tg.bulletins.sanitize(
                [
                    SimpleNamespace(
                        id=7,
                        date=datetime.now(timezone.utc),
                        raw_text="Security researchers confirmed a new ransomware campaign. See https://example.invalid/test",
                    ),
                    SimpleNamespace(id=6, noforwards=True, raw_text="Protected post"),
                    SimpleNamespace(
                        id=5,
                        date=datetime.now(timezone.utc),
                        raw_text="password=example and public ransomware keyword",
                    ),
                ],
                "cti_fixture",
                8,
            )
            assert page["before"] == 5 and len(page["rows"]) == 1
            assert "example.invalid" not in str(page) and "cti_fixture" not in str(page)
            for call in tg.save_matched_leak.call_args_list:
                post = call.args[0]
                assert post["evidence"]["forward_origin"]["message_id"] == post["message_id"]
                assert post["evidence"]["ai_relevance"] == {"profile": "v4", "label": "relevant"}
            tg.remember_public_channel.assert_called_once()
            print(
                "Local AI + route OK. Simulated Telegram pre-check, pending, join, confirmation and evidence verified."
            )


if __name__ == "__main__":
    asyncio.run(run())
