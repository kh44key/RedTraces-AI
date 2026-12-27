"""Telegram decision policy. Only public channel text reaches the local classifier."""

import math
import re

import httpx

MODEL_URL = "http://redtraces-api:8000/api/ai/classify"
POLICY = "public-cti-v1"
LABELS = {"relevant", "low_relevance"}
ENGLISH = re.compile(
    r"\b(?:the|and|for|from|with|has|are|have|this|after|about|into|a|is|in|of|to|new|security|attack|vulnerability|malware|ransomware|phishing|breach)\b",
    re.IGNORECASE,
)


def monitored_limit(value):
    """A project ceiling, independent of the platform's membership limit."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 20
    return min(500, max(0, number))


def preserve_join_time(current, previous):
    """Keep a confirmed historical join separate from this check's membership."""
    if (
        isinstance(previous, dict)
        and previous.get("policy") == POLICY
        and previous.get("name") == current.get("name")
    ):
        stamp = previous.get("first_joined_at")
        if not stamp and all(
            previous.get(k) is True for k in ("joined_now", "member_verified", "tracked", "qualified")
        ):
            # Older assessments had only a check timestamp and a per-run flag.
            stamp = previous.get("assessed_at")
        if isinstance(stamp, str) and stamp:
            current["first_joined_at"] = stamp
            return
    if all(current.get(k) is True for k in ("joined_now", "member_verified", "tracked", "qualified")):
        current["first_joined_at"] = current["assessed_at"]


def allowed_handles(config):
    result = set()
    for raw in config.split(","):
        m = re.fullmatch(
            r"(?:(?:https?://)?t\.me/|@)?([A-Za-z0-9_]{5,32})/?", raw.strip(), re.IGNORECASE
        )
        if m:
            result.add(m[1].lower())
    return result


def english_candidate(text):
    content = re.sub(r"(?:https?://|www\.)\S+|@\w+", " ", text, flags=re.IGNORECASE)
    letters = [c for c in content if c.isalpha()]
    return (
        len(letters) >= 12
        and sum(c.isascii() for c in letters) >= 0.85 * len(letters)
        and bool(ENGLISH.search(content))
    )


async def predict(session, text, evidence=None):
    if not english_candidate(text):
        return "not_evaluated"
    try:
        response = await session.post(
            MODEL_URL, json={"profile": "v4", "language": "en", "text": text[:6000]}
        )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or result.get("available") is not True:
            return "unavailable"
        label = result.get("label")
        score = result.get("margin")
        if not str(result.get("model", "")).startswith("Social v4") or label not in LABELS:
            return "unavailable"
        if (
            type(score) not in (int, float)
            or not math.isfinite(score)
            or (score >= 0) != (label == "relevant")
        ):
            return "unavailable"
        if evidence is not None and result.get("threshold") == 0.53:
            evidence["margin"] = round(score, 5)
        return label
    except (ValueError, TypeError, httpx.HTTPError):
        return "unavailable"


def summarize(votes):
    n = len(votes)
    evaluated = sum(label in LABELS for rules, label in votes)
    positives = sum(label == "relevant" for rules, label in votes)
    both = sum(bool(rules) and label == "relevant" for rules, label in votes)
    unavailable = any(label == "unavailable" for _, label in votes)
    qualified = not unavailable and evaluated >= 5 and both >= 3 and both * 100 >= 35 * n
    if unavailable:
        reason = "Local model unavailable. Automatic joining blocked."
    elif evaluated < 5:
        reason = "Fewer than five English posts could be scored."
    elif qualified:
        reason = "Model and CTI context checks agree on enough posts."
    else:
        reason = "Too few posts passed both checks."
    return dict(
        policy=POLICY,
        model="Social v4",
        posts=n,
        evaluated=evaluated,
        ai_relevant=positives,
        rule_relevant=sum(bool(r) for r, _ in votes),
        relevant=both,
        qualified=qualified,
        score=round(100 * both / max(n, 1)),
        reason=reason,
        state="Qualified"
        if qualified
        else "Needs review"
        if unavailable or evaluated < 5
        else "Not retained",
    )


async def classify_sample(posts, rule):
    votes = []
    evidence = []
    async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as local:
        unavailable = False
        for index, post in enumerate(posts, 1):
            context = bool(rule(post.raw_text)[0])
            item = {"number": index, "context": context}
            label = "not_evaluated" if unavailable else await predict(local, post.raw_text, item)
            unavailable = unavailable or label == "unavailable"
            item.update(label=label, passed=context and label == "relevant")
            evidence.append(item)
            votes.append((context, label))
    result = summarize(votes)
    result["decisions"] = evidence
    matches = [p for p, (hit, label) in zip(posts, votes) if hit and label == "relevant"]
    return result, matches


async def verify_or_join(result, requested, tracked, capacity, check_member, join):
    """Receiving a join acknowledgement never substitutes for a membership check."""
    member = await check_member()
    result.update(
        member_verified=member, tracked=tracked, join_requested=requested, joined_now=False
    )
    if member and tracked:
        result["membership"] = "Verified member"
    elif member:
        result["membership"] = "Member, monitoring off"
    else:
        result["membership"] = "Not a member"
    if not requested or not result["qualified"]:
        return False
    if not tracked and not capacity:
        result["reason"] = "Monitoring capacity reached. No membership changed."
        return False
    if not member:
        await join()
        member = await check_member()
        result.update(
            member_verified=member,
            joined_now=member,
            membership="Verified member" if member else "Join unconfirmed",
        )
    if not member:
        result.update(state="Needs review", reason="Telegram did not confirm membership.")
    return member
