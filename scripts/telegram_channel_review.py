"""Review only configured public broadcasts. Joins are opt-in, confirmed and checkpointed."""

import argparse
import hashlib
import json
import sqlite3
import time
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from atlas_snapshot import channel_list

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "outputs/dashboard-static/telegram-review.json"


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


api = build_opener(ProxyHandler({}), LocalOnly())


def request(route, body=None):
    payload = json.dumps(body).encode() if body is not None else None
    req = Request(
        "http://127.0.0.1:8101/" + route, data=payload, headers={"Content-Type": "application/json"}
    )
    with api.open(req, timeout=180) as response:
        return json.load(response)


def digest(handle):
    return hashlib.sha256(handle.encode()).hexdigest()


def transient_failure(status, detail):
    """Allow rolling upgrades from the collector's old HTTP 400 wrapper."""
    if status == 503:
        return True
    return status == 400 and detail in {
        f"Source could not be assessed ({name})."
        for name in (
            "TimeoutError", "TimedOutError", "ConnectionError", "OSError",
            "ConnectionRefusedError", "ConnectionAbortedError", "ConnectionResetError",
            "BrokenPipeError", "ServerError", "ReadTimeout", "ConnectTimeout",
        )
    }


def decision(item, apply):
    if item.get("policy") != "public-cti-v1":
        return "unavailable"
    if item.get("joined_now"):
        if not (
            apply and item.get("qualified") and item.get("member_verified") and item.get("tracked")
        ):
            raise ValueError("Unconfirmed join")
        return "joined"
    if any(p["label"] == "unavailable" for p in item.get("decisions", [])):
        return "model_retry"
    if not item.get("qualified"):
        return "review" if item["evaluated"] < 5 else "declined"
    if item.get("member_verified") and item.get("tracked"):
        return "verified"
    if not apply:
        return "eligible"
    if "capacity reached" in item["reason"].lower():
        return "capacity"
    return "pending"


def persist(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data) + "\n", encoding="ascii")
    temp.replace(path)


def run(folder, join):
    folder.mkdir(exist_ok=True, parents=True)
    lock = sqlite3.connect(folder / "review-lock.sqlite", timeout=1)
    lock.execute("BEGIN EXCLUSIVE")
    store = folder / "review-state.json"
    state = json.loads(store.read_text()) if store.exists() else {}
    rows = state.setdefault("rows", {})
    names, _ = channel_list(ROOT / ".env")
    allowed = {digest(h): h for h in names}
    summary = request("monitor-summary")
    if not allowed or summary["configured"] != len(allowed):
        raise RuntimeError("Collector configuration does not match the local public list")

    def save(status):
        persist(store, state)
        active = [rows[k] for k in allowed if k in rows]
        counts = Counter(r["outcome"] for r in active)
        report = dict(
            status=status,
            updated=int(time.time()),
            configured=len(allowed),
            processed=len(active),
            capacity=summary["capacity"],
            watched=summary["watched"],
            qualified=sum(r["qualified"] for r in active),
            joined=counts["joined"],
            verified=counts["verified"] + counts["joined"],
            unavailable=counts["unavailable"],
            waiting=counts["eligible"],
            pending=counts["pending"],
            review=counts["review"],
            scored=sum(r["scored"] for r in active),
            imported=sum(r["imported"] for r in active),
            retry_at=state.get("wait", 0),
        )
        persist(PUBLIC, report)
        print(json.dumps(report), flush=True)

    if state.get("halted"):
        save("Paused")
        return
    if state.get("inflight"):
        state["next_join"] = max(time.time() + 60, state.get("next_join", 0))
    save("Reviewing")
    while True:
        now = time.time()
        wait = state.get("wait", 0)
        if wait > now:
            save("Cooling down")
            time.sleep(max(1, wait - now))
            continue
        active, _ = channel_list(ROOT / ".env")
        if set(active) != set(allowed.values()):
            save("Configuration changed")
            return
        try:
            summary = request("monitor-summary")
            if not summary["online"]:
                save("Reconnecting")
                time.sleep(60)
                continue
        except (OSError, ValueError):
            time.sleep(60)
            continue
        can_join = join and not state.get("limit") and summary["watched"] < summary["capacity"]
        ready = can_join and now >= state.get("next_join", 0)
        eligible = [k for k in allowed if rows.get(k, {}).get("outcome") == "eligible"]
        left = [k for k in allowed if k not in rows]
        if eligible and ready:
            key = eligible[0]
        elif left:
            key = left[0]
        elif eligible and can_join:
            save("Awaiting next join")
            time.sleep(max(1, min(60, state.get("next_join", 0) - now)))
            continue
        else:
            save("Reviewed")
            break
        handle = allowed[key]
        if ready:
            # An ambiguous disconnect must not cause an immediate second join.
            state["inflight"] = key
            persist(store, state)
        result = {}
        try:
            result = request("qualify-channel", dict(handle=handle, join_if_relevant=ready))
            if result.get("name", "").lower() != handle:
                raise ValueError("Unexpected channel")
            outcome = decision(result, ready)
            if outcome == "model_retry":
                state["wait"] = int(time.time()) + 90
                save("Model warming up")
                continue
            if outcome == "joined":
                state["next_join"] = int(time.time()) + 60
                summary["watched"] += 1
        except HTTPError as error:
            try:
                detail = str(json.load(error).get("detail", ""))
            except ValueError:
                detail = ""
            if error.code == 429:
                delay = error.headers.get("Retry-After", "")
                if not delay.isdecimal():
                    state["halted"] = True
                    save("Paused")
                    break
                state["wait"] = int(time.time()) + max(60, int(delay) + 10)
                save("Cooling down")
                continue
            if transient_failure(error.code, detail):
                # Do not mark this channel as unavailable. A disconnect after
                # sending a join leaves its outcome uncertain until rechecked.
                state["wait"] = int(time.time()) + 90
                state["next_join"] = max(state.get("next_join", 0), state["wait"] + 60)
                save("Reconnecting")
                continue
            if error.code == 409 and "membership limit" in detail:
                state["limit"] = True
                save("Assessments only")
                continue
            if error.code == 409 and "Approval pending" in detail:
                outcome = "pending"
                state["next_join"] = int(time.time()) + 60
            elif error.code == 409 or error.code >= 500:
                time.sleep(30)
                continue
            elif error.code in (400, 422):
                outcome = "unavailable"
            else:
                save("Configuration changed")
                return
        except (OSError, ValueError):
            state["wait"] = int(time.time()) + 90
            state["next_join"] = state["wait"] + 60
            save("Reconnecting")
            continue
        state.pop("inflight", None)
        rows[key] = dict(
            outcome=outcome,
            scored=int(result.get("evaluated", 0)),
            imported=int(result.get("imported", 0)),
            qualified=bool(result.get("qualified")),
        )
        save("Reviewing")
        time.sleep(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_directory", type=Path)
    parser.add_argument("--join-qualified", action="store_true")
    opts = parser.parse_args()
    run(opts.private_directory, opts.join_qualified)
