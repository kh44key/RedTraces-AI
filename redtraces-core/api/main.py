"""FastAPI application serving collected-message history and live updates."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import smtplib
import uuid
from email.message import EmailMessage
from urllib.error import URLError, HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request as UrlRequest, urlopen
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import AnyHttpUrl, BaseModel, Field, field_validator
import redis.asyncio as redis
from sqlalchemy import delete, func, or_, select, text

from common.db import AsyncSessionFactory, engine, init_db
from common.apt_auth import email_code_hash, hash_password, new_session_token, session_token_hash, verify_password
from common.false_flag import ATTACK_ID, SIGNALS, assess_false_flag, compare_claim_to_profiles
from common.models import AptAuditEvent, AptEmailChallenge, AptReviewCase, AptSession, AptUser, CollectedMessage, DarkWebClaim, IocLookupHistory
from common.relevance_ai import model_status, social_status
from api.relevance import router as relevance_router, ai_status
from common.social_review import review_status
from fastapi.middleware.gzip import GZipMiddleware
from api.triage import register as register_triage, refresh_loop
from common.ioc_providers import configuration as reputation_configuration, enabled as reputation_enabled
from common.ioc_auto_enrichment import enrich_one, interval_seconds
from common.ioc_auto_enrichment import automatic_enrichment_loop


OUTPUT_DIRECTORY = Path(os.getenv("OUTPUT_DIRECTORY", "/output"))
STIX_STORE_PATH = Path(
    os.getenv("STIX_STORE_PATH", str(OUTPUT_DIRECTORY / "stix_store.sqlite3"))
)
FALSE_FLAG_CASEBOOK_PATH = Path(__file__).resolve().parents[1] / "common" / "false_flag_cases.json"
FALSE_FLAG_PROFILES_PATH = Path(__file__).resolve().parents[1] / "common" / "attack_group_profiles.json"
LEGACY_TELEGRAM_API = os.getenv("TELEGRAM_LEGACY_API_URL", "http://telegram:8000").rstrip("/")
PUBLIC_UPSTREAMS = {
    "reddit": "http://redtracesai-api-1:8000/api/messages?platform=reddit&limit=200",
    "twitter": "http://twitter:8000/leaks?limit=200",
    "facebook": "http://facebook:8000/leaks?limit=200",
    "instagram": "http://instagram:8000/leaks?limit=200",
    "forums": "http://forums:8000/api/data?limit=200",
}


def serialize_message(message: CollectedMessage) -> dict[str, Any]:
    if message.platform == "darkweb":
        return {
            "id": str(message.id), "platform": message.platform,
            "source": message.source,
            "raw_text": "Dark-web content redacted; review safe claim metadata only.",
            "author": None, "url": None,
            "collected_at": message.collected_at.isoformat(),
            "posted_at": message.posted_at.isoformat() if message.posted_at else None,
            "metadata": {"redacted": True, "content_reference_sha256": (message.metadata_ or {}).get("content_reference_sha256")},
            "attachments": [],
        }
    # Explicit ATT&CK identifiers are leads for an analyst, not verified behavioral mappings.
    candidates = []
    for match in re.finditer(r'(?<![A-Za-z0-9])T\d{4}(?:\.\d{3})?(?![A-Za-z0-9]|\.\d)', message.raw_text or '', re.IGNORECASE):
        technique = match.group().upper()
        if not any(item['technique_id'] == technique for item in candidates):
            candidates.append({'technique_id': technique, 'evidence_excerpt': (message.raw_text or '')[max(0, match.start()-80):match.end()+80], 'status': 'unreviewed_explicit_mention', 'catalog_version': '20.0'})
    return {
        "id": str(message.id),
        "platform": message.platform,
        "source": message.source,
        "raw_text": message.raw_text,
        "author": message.author,
        "url": message.url,
        "collected_at": message.collected_at.isoformat(),
        "posted_at": message.posted_at.isoformat() if message.posted_at else None,
        "metadata": message.metadata_,
        "attack_candidates": candidates,
        "attachments": message.attachments,
    }


async def redact_legacy_darkweb_content() -> None:
    """Retain historical counts and dates while replacing raw forum content with hashes."""
    async with AsyncSessionFactory() as session:
        rows = list((await session.scalars(select(CollectedMessage).where(CollectedMessage.platform == "darkweb"))).all())
        changed = False
        for row in rows:
            metadata = row.metadata_ or {}
            if metadata.get("redacted") is True and row.url is None and row.author is None and not row.attachments:
                continue
            source_material = f"{row.url or ''}\n{row.raw_text}".encode("utf-8", errors="replace")
            row.raw_text = "Dark-web content redacted; review safe claim metadata only."
            row.author = None
            row.url = None
            row.attachments = []
            row.metadata_ = {
                "redacted": True,
                "retention_policy": "metadata_only",
                "content_reference_sha256": hashlib.sha256(source_material).hexdigest(),
            }
            changed = True
        if changed:
            await session.commit()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await init_db()
    await redact_legacy_darkweb_content()
    await _bootstrap_apt_admin()
    worker = asyncio.create_task(automatic_enrichment_loop())
    triage_worker = asyncio.create_task(refresh_loop())
    warmup = asyncio.create_task(asyncio.to_thread(review_status))
    try:
        yield
    finally:
        worker.cancel()
        triage_worker.cancel()
        warmup.cancel()
        await asyncio.gather(triage_worker, warmup, return_exceptions=True)
        try:
            await worker
        except asyncio.CancelledError:
            pass
        await engine.dispose()


app = FastAPI(title="RedTraces AI", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=4096, compresslevel=3)
frontend_origins = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGIN", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def require_dashboard_session(request: Request, call_next: Any) -> Response:
    """Protect dashboard APIs as well as the React shell from unauthenticated reads."""
    if os.getenv("REDTRACES_AUTH_ENABLED", "true").strip().lower() in {"0", "false", "no", "off"}:
        return await call_next(request)
    path = request.url.path
    open_paths = {"/health", "/health/ready", "/api/public/health", "/api/intelligence/apt/auth/login", "/api/intelligence/apt/auth/verify"}
    collector_ingest = path == "/api/public/messages" and request.method == "POST"
    if path not in open_paths and not collector_ingest and request.method != "OPTIONS":
        token = request.cookies.get(APT_SESSION_COOKIE, "")
        if not token:
            return JSONResponse({"detail": "Sign in to access RedTraces"}, status_code=401)
        now = datetime.now(timezone.utc)
        async with AsyncSessionFactory() as session:
            valid = await session.scalar(
                select(AptSession.id)
                .join(AptUser, AptUser.id == AptSession.user_id)
                .where(
                    AptSession.token_hash == session_token_hash(token),
                    AptSession.expires_at > now,
                    AptUser.active.is_(True),
                )
            )
        if not valid:
            return JSONResponse({"detail": "Session expired; sign in again"}, status_code=401)
    return await call_next(request)

APT_SESSION_COOKIE = "redtraces_apt_session"
APT_SESSION_TTL = timedelta(minutes=30)
APT_LOGIN_WINDOW_SECONDS = 900
APT_LOGIN_MAX_ATTEMPTS = 8
_apt_login_attempts: dict[str, list[float]] = {}


class FalseFlagObservation(BaseModel):
    signal_id: str = Field(min_length=1, max_length=64)
    direction: Literal[
        "supports_deception", "supports_consistency", "inconclusive", "unknown"
    ]
    evidence_strength: float = Field(default=0.0, ge=0.0, le=1.0)
    source_reliability: float = Field(default=0.0, ge=0.0, le=1.0)
    independent_sources: int = Field(default=0, ge=0, le=100)
    evidence_refs: list[str] = Field(default_factory=list, max_length=10)
    note: str = Field(default="", max_length=500)


class FalseFlagAssessmentRequest(BaseModel):
    observations: list[FalseFlagObservation] = Field(default_factory=list, max_length=8)
    ttp_match_score: float | None = Field(default=None, ge=0.0, le=1.0)


class AptLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=512)


class AptUserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=128, pattern=r"^[a-zA-Z0-9._-]+$")
    password: str = Field(min_length=14, max_length=512)
    email: str = Field(min_length=6, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: Literal["analyst", "reviewer"]


def external_hosts(source, references):
    """Count distinct other hosts, never assume editorial independence."""
    def host(url):
        return (urlparse(str(url)).hostname or "").lower().rstrip(".").removeprefix("www.")
    return sorted({host(url) for url in references} - {"", host(source)})


async def protect_split(session, model, family, split):
    family = " ".join(family.lower().split())
    if len(family) < 2:
        raise HTTPException(422, detail="A stable incident family is required")
    # Serialize concurrent first labels for a family, even before a sibling exists.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:family))"), {"family": family})
    normalized = func.regexp_replace(func.lower(func.btrim(model.case_family)), r"\s+", " ", "g")
    conflict = await session.scalar(select(model.id).where(
        normalized == family, model.evaluation_split != split).limit(1))
    if conflict:
        raise HTTPException(409, detail="Keep one incident family in a single evaluation split")
    return family


class AptEvidenceRecord(BaseModel):
    technique_id: str = Field(pattern=r"^T\d{4}(?:\.\d{3})?$")
    source_url: AnyHttpUrl
    source_title: str = Field(min_length=1, max_length=240)
    evidence_excerpt: str = Field(min_length=20, max_length=1200)
    source_quality: Literal["government", "peer_reviewed", "vendor_research", "reputable_media", "unverified"]
    observed_date: date


class ClaimConsistencyRequest(BaseModel):
    claimed_attack_id: str = Field(pattern=r"^G\d{4}$")
    observed_techniques: list[str] = Field(min_length=1, max_length=100)
    evidence_records: list[AptEvidenceRecord] = Field(min_length=1, max_length=100)


class AptCaseCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    claimed_attack_id: str | None = Field(default=None, pattern=r"^G\d{4}$")
    evidence_records: list[AptEvidenceRecord] = Field(min_length=1, max_length=100)


class AptCaseReviewRequest(BaseModel):
    decision: Literal["accepted_for_triage", "rejected", "inconclusive"]
    status: Literal["in_review", "closed"]
    note: str = Field(min_length=10, max_length=2000)
    independently_labeled_group_id: str | None = Field(default=None, pattern=r"^G\d{4}$")
    independent_label_source_url: AnyHttpUrl | None = None
    case_family: str | None = Field(default=None, min_length=2, max_length=240)
    evaluation_split: Literal["development", "test"] | None = None


class AptEmailVerifyRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    code: str = Field(pattern=r"^\d{6}$")


DarkWebOutcome = Literal[
    "corroborated", "plausible_but_unverified",
    "likely_recycled_or_inconsistent", "inconclusive",
]
_SENSITIVE_CLAIM_PATTERN = re.compile(
    r"(?i)(?:\b(?:password|passwd|secret|api[_ -]?key|access[_ -]?token)\s*[:=]|"
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|\b(?:\d[ -]*?){13,19}\b)"
)


def _safe_claim_text(value: str) -> str:
    cleaned = value.strip()
    if _SENSITIVE_CLAIM_PATTERN.search(cleaned):
        raise ValueError("Do not include personal records, credentials, or payment data; keep only a redacted claim summary")
    return cleaned


class DarkWebClaimCreateRequest(BaseModel):
    claim_summary: str = Field(min_length=10, max_length=700)
    source_name: str = Field(min_length=2, max_length=180)
    source_reference: AnyHttpUrl
    observed_at: datetime
    provenance_notes: str = Field(min_length=10, max_length=1200)
    source_quality: Literal["official_statement", "government", "independent_research", "reputable_media", "claimant_only", "unknown"] = "unknown"
    corroboration_references: list[AnyHttpUrl] = Field(default_factory=list, max_length=10)
    internal_consistency: Literal["consistent", "inconsistent", "unknown"] = "unknown"
    recency_assessment: Literal["current", "possibly_recycled", "old", "unknown"] = "unknown"

    @field_validator("claim_summary", "provenance_notes")
    @classmethod
    def redact_sensitive_material(cls, value: str) -> str:
        return _safe_claim_text(value)

    @field_validator("source_reference")
    @classmethod
    def require_safe_public_reference(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.scheme != "https" or (value.host or "").lower().endswith(".onion"):
            raise ValueError("Use a public HTTPS report or redacted evidence reference, not a direct onion link")
        return value

    @field_validator("corroboration_references")
    @classmethod
    def require_independent_https_references(cls, values: list[AnyHttpUrl]) -> list[AnyHttpUrl]:
        if any(value.scheme != "https" or (value.host or "").lower().endswith(".onion") for value in values):
            raise ValueError("Corroboration references must be public HTTPS sources, not direct onion links")
        return values


class DarkWebClaimReviewRequest(BaseModel):
    outcome: DarkWebOutcome
    note: str = Field(min_length=10, max_length=1200)

    @field_validator("note")
    @classmethod
    def redact_sensitive_material(cls, value: str) -> str:
        return _safe_claim_text(value)


class DarkWebBenchmarkLabelRequest(BaseModel):
    independent_label: DarkWebOutcome
    independent_label_source: AnyHttpUrl
    evaluation_split: Literal["development", "test"]
    case_family: str = Field(min_length=2, max_length=240)

    @field_validator("independent_label_source")
    @classmethod
    def require_safe_public_reference(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.scheme != "https" or (value.host or "").lower().endswith(".onion"):
            raise ValueError("Use a public HTTPS independent source, not a direct onion link")
        return value


async def _bootstrap_apt_admin() -> None:
    """Create the first admin only when explicitly provisioned by environment."""
    username = os.getenv("REDTRACES_BOOTSTRAP_ADMIN_USERNAME", "admin").strip()
    password = os.getenv("REDTRACES_BOOTSTRAP_ADMIN_PASSWORD", "")
    email = os.getenv("REDTRACES_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    if not password:
        return
    if len(password) < 12:
        raise RuntimeError("REDTRACES_BOOTSTRAP_ADMIN_PASSWORD must be at least 12 characters")
    if not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise RuntimeError("REDTRACES_BOOTSTRAP_ADMIN_EMAIL must be a valid mailbox for sign-in verification")
    async with AsyncSessionFactory() as session:
        existing = await session.scalar(select(AptUser).where(AptUser.username == username))
        if existing:
            if not existing.email:
                existing.email = email
                existing.email_verified = False
                await session.commit()
            return
        user = AptUser(username=username, email=email, email_verified=False, password_hash=await asyncio.to_thread(hash_password, password), role="admin")
        session.add(user)
        await session.flush()
        await append_apt_audit(session, "user.bootstrap_created", {"created_role": user.role}, actor=user)
        await session.commit()


def _otp_pepper() -> str:
    pepper = os.getenv("REDTRACES_OTP_PEPPER", "")
    if len(pepper) < 32:
        raise HTTPException(status_code=503, detail="Email verification is not configured; contact the administrator")
    return pepper


def _send_email_code(recipient: str, code: str) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM", username).strip()
    if not host or not username or not password or not sender:
        raise RuntimeError("Email delivery is not configured")
    message = EmailMessage()
    message["Subject"] = "Your RedTraces sign-in verification code"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(f"Your RedTraces verification code is {code}. It expires in 10 minutes. If you did not request this code, ignore this email.")
    port = int(os.getenv("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=15) as client:
        if os.getenv("SMTP_USE_TLS", "true").lower() == "true":
            client.starttls()
        client.login(username, password)
        client.send_message(message)


async def current_apt_user(request: Request) -> AptUser:
    origin = request.headers.get("origin")
    if origin and origin not in frontend_origins:
        raise HTTPException(status_code=403, detail="Request origin is not an allowed RedTraces dashboard")
    if os.getenv("REDTRACES_APT_AUTH_ENABLED", "true").strip().lower() in {"0", "false", "no", "off"}:
        # Local-only convenience mode: operate as the provisioned bootstrap admin.
        # The Compose API port is loopback-bound; do not enable this for shared deployments.
        username = os.getenv("REDTRACES_BOOTSTRAP_ADMIN_USERNAME", "admin").strip()
        async with AsyncSessionFactory() as session:
            user = await session.scalar(select(AptUser).where(AptUser.username == username, AptUser.active.is_(True)))
            if user is None:
                raise HTTPException(status_code=503, detail="Local APT access requires a provisioned bootstrap administrator")
            return user
    token = request.cookies.get(APT_SESSION_COOKIE, "")
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to access APT review records")
    now = datetime.now(timezone.utc)
    async with AsyncSessionFactory() as session:
        row = (await session.execute(
            select(AptUser).join(AptSession, AptSession.user_id == AptUser.id)
            .where(AptSession.token_hash == session_token_hash(token), AptSession.expires_at > now, AptUser.active.is_(True))
        )).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=401, detail="Session expired or revoked; sign in again")
        return row


def require_apt_role(user: AptUser, allowed: set[str]) -> AptUser:
    if user.role not in allowed:
        raise HTTPException(status_code=403, detail="Your account role cannot perform this action")
    return user


async def append_apt_audit(
    session: Any,
    event_type: str,
    payload: dict[str, Any],
    *,
    actor: AptUser | None = None,
    case_id: Any = None,
) -> AptAuditEvent:
    """Serialize audit writes and link each event to its predecessor hash."""
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('redtraces:apt_audit_chain'))"))
    previous = await session.scalar(select(AptAuditEvent).order_by(AptAuditEvent.created_at.desc(), AptAuditEvent.id.desc()).limit(1))
    previous_hash = previous.event_hash if previous else "0" * 64
    event_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)
    if previous and created_at <= previous.created_at:
        created_at = previous.created_at + timedelta(microseconds=1)
    audit_payload = {"actor_username": actor.username if actor else "system", **payload}
    envelope = {
        "id": str(event_id),
        "event_type": event_type,
        "case_id": str(case_id) if case_id else None,
        "actor_id": str(actor.id) if actor else None,
        "payload": audit_payload,
        "created_at": created_at.isoformat(),
        "previous_hash": previous_hash,
    }
    digest = hashlib.sha256(json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
    event = AptAuditEvent(id=event_id, case_id=case_id, actor_id=actor.id if actor else None, event_type=event_type, payload=audit_payload, previous_hash=previous_hash, event_hash=digest, created_at=created_at)
    session.add(event)
    return event


register_triage(app, current_apt_user, append_apt_audit)


def serialize_apt_case(case: AptReviewCase) -> dict[str, Any]:
    return {
        "id": str(case.id), "title": case.title, "status": case.status,
        "claimed_attack_id": case.claimed_attack_id,
        "observed_techniques": case.observed_techniques,
        "evidence_records": case.evidence_records,
        "comparison": case.comparison,
        "catalog_version": case.catalog_version,
        "catalog_retrieved_at": case.catalog_retrieved_at,
        "created_by": str(case.created_by), "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(), "review_decision": case.review_decision,
        "review_note": case.review_note, "reviewed_by": str(case.reviewed_by) if case.reviewed_by else None,
        "reviewed_at": case.reviewed_at.isoformat() if case.reviewed_at else None,
        "independently_labeled_group_id": case.independently_labeled_group_id,
        "independent_label_source_url": case.independent_label_source_url,
        "case_family": case.case_family, "evaluation_split": case.evaluation_split,
    }


def serialize_darkweb_claim(
    claim: DarkWebClaim,
    *,
    created_by_username: str | None = None,
    reviewed_by_username: str | None = None,
    independent_labeled_by_username: str | None = None,
) -> dict[str, Any]:
    return {
        "id": str(claim.id), "claim_summary": claim.claim_summary,
        "source_name": claim.source_name, "source_reference": claim.source_reference,
        "observed_at": claim.observed_at.isoformat(), "provenance_notes": claim.provenance_notes,
        "source_quality": claim.source_quality,
        "independent_corroboration_count": len(external_hosts(claim.source_reference, claim.corroboration_references)),
        "independence_verified": False,
        "corroboration_references": claim.corroboration_references,
        "internal_consistency": claim.internal_consistency,
        "recency_assessment": claim.recency_assessment,
        "outcome": claim.proposed_outcome, "review_status": claim.review_status,
        "review_note": claim.review_note, "created_by": str(claim.created_by),
        "created_by_username": created_by_username,
        "created_at": claim.created_at.isoformat(),
        "reviewed_by": str(claim.reviewed_by) if claim.reviewed_by else None,
        "reviewed_by_username": reviewed_by_username,
        "reviewed_at": claim.reviewed_at.isoformat() if claim.reviewed_at else None,
        "independent_label": claim.independent_label,
        "independent_label_source": claim.independent_label_source,
        "independent_labeled_by": str(claim.independent_labeled_by) if claim.independent_labeled_by else None,
        "independent_labeled_by_username": independent_labeled_by_username,
        "evaluation_split": claim.evaluation_split, "case_family": claim.case_family,
    }


@app.post("/api/intelligence/apt/auth/login")
async def apt_login(payload: AptLoginRequest, request: Request, response: Response) -> dict[str, Any]:
    """Verify credentials and send a one-time code without revealing the mailbox."""
    now_epoch = datetime.now(timezone.utc).timestamp()
    client_ip = request.client.host if request.client else "unknown"
    recent = [stamp for stamp in _apt_login_attempts.get(client_ip, []) if now_epoch - stamp < APT_LOGIN_WINDOW_SECONDS]
    if len(recent) >= APT_LOGIN_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many sign-in attempts; wait 15 minutes and retry")
    _apt_login_attempts[client_ip] = recent
    async with AsyncSessionFactory() as session:
        user = await session.scalar(select(AptUser).where(AptUser.username == payload.username))
        valid = bool(user and user.active and await asyncio.to_thread(verify_password, payload.password, user.password_hash))
        if not valid:
            recent.append(now_epoch)
            _apt_login_attempts[client_ip] = recent
            return {"status": "code_sent", "message": "If the username and password are valid, a verification code has been sent to the email on file. Enter that code to continue."}
        _apt_login_attempts.pop(client_ip, None)
        if not user.email:
            raise HTTPException(status_code=503, detail="Email verification is not configured for this account")
        pepper = _otp_pepper()
        sent_recently = await session.scalar(select(func.count()).select_from(AptEmailChallenge).where(
            AptEmailChallenge.user_id == user.id,
            AptEmailChallenge.created_at >= datetime.now(timezone.utc) - timedelta(minutes=15),
        ))
        if sent_recently and sent_recently >= 3:
            raise HTTPException(status_code=429, detail="Too many verification codes requested; wait 15 minutes and retry")
        await session.execute(delete(AptEmailChallenge).where(AptEmailChallenge.user_id == user.id, AptEmailChallenge.consumed_at.is_(None)))
        code = f"{secrets.randbelow(1_000_000):06d}"
        challenge = AptEmailChallenge(user_id=user.id, code_hash=email_code_hash(code, pepper), expires_at=datetime.now(timezone.utc) + timedelta(minutes=10))
        session.add(challenge)
        await session.commit()
        try:
            await asyncio.to_thread(_send_email_code, user.email, code)
        except Exception as error:
            await session.execute(delete(AptEmailChallenge).where(AptEmailChallenge.id == challenge.id))
            await session.commit()
            raise HTTPException(status_code=503, detail="Email delivery is temporarily unavailable; contact the administrator") from error
        await append_apt_audit(session, "session.otp_sent", {"challenge_id": str(challenge.id), "expires_at": challenge.expires_at.isoformat()}, actor=user)
        await session.commit()
    return {"status": "code_sent", "message": "If the username and password are valid, a verification code has been sent to the email on file. Enter that code to continue."}


@app.post("/api/intelligence/apt/auth/verify")
async def apt_verify_email_code(payload: AptEmailVerifyRequest, response: Response) -> dict[str, Any]:
    pepper = _otp_pepper()
    async with AsyncSessionFactory() as session:
        user = await session.scalar(select(AptUser).where(AptUser.username == payload.username, AptUser.active.is_(True)))
        if not user:
            raise HTTPException(status_code=401, detail="The code is invalid or expired")
        challenge = await session.scalar(select(AptEmailChallenge).where(
            AptEmailChallenge.user_id == user.id,
            AptEmailChallenge.consumed_at.is_(None),
            AptEmailChallenge.expires_at > datetime.now(timezone.utc),
        ).order_by(AptEmailChallenge.created_at.desc()).limit(1))
        if not challenge:
            raise HTTPException(status_code=401, detail="The code is invalid or expired")
        if challenge.attempt_count >= 5:
            raise HTTPException(status_code=429, detail="Too many code attempts; request a new verification code")
        if not hmac.compare_digest(challenge.code_hash, email_code_hash(payload.code, pepper)):
            challenge.attempt_count += 1
            await session.commit()
            raise HTTPException(status_code=401, detail="The code is invalid or expired")
        challenge.consumed_at = datetime.now(timezone.utc)
        user.email_verified = True
        raw_token = new_session_token()
        expires_at = datetime.now(timezone.utc) + APT_SESSION_TTL
        session.add(AptSession(user_id=user.id, token_hash=session_token_hash(raw_token), expires_at=expires_at))
        await append_apt_audit(session, "session.email_verified_login", {"expires_at": expires_at.isoformat()}, actor=user)
        await session.commit()
    response.set_cookie(
        APT_SESSION_COOKIE, raw_token, httponly=True,
        secure=os.getenv("SESSION_COOKIE_SECURE", "true").lower() == "true",
        samesite="strict", path="/api",
    )
    return {"id": str(user.id), "username": user.username, "role": user.role, "expires_at": expires_at.isoformat()}


@app.get("/api/intelligence/apt/auth/me")
async def apt_me(user: AptUser = Depends(current_apt_user)) -> dict[str, str]:
    return {"id": str(user.id), "username": user.username, "role": user.role}


@app.post("/api/intelligence/apt/auth/logout")
async def apt_logout(request: Request, response: Response, user: AptUser = Depends(current_apt_user)) -> dict[str, str]:
    token = request.cookies.get(APT_SESSION_COOKIE, "")
    async with AsyncSessionFactory() as session:
        await session.execute(delete(AptSession).where(AptSession.token_hash == session_token_hash(token)))
        await append_apt_audit(session, "session.logout", {}, actor=user)
        await session.commit()
    response.delete_cookie(APT_SESSION_COOKIE, path="/api", httponly=True, secure=os.getenv("SESSION_COOKIE_SECURE", "true").lower() == "true", samesite="strict")
    return {"status": "signed_out"}


@app.post("/api/intelligence/apt/users")
async def apt_create_user(payload: AptUserCreateRequest, user: AptUser = Depends(current_apt_user)) -> dict[str, str]:
    require_apt_role(user, {"admin"})
    email = payload.email.strip().lower()
    async with AsyncSessionFactory() as session:
        if await session.scalar(select(AptUser.id).where(AptUser.username == payload.username)):
            raise HTTPException(status_code=409, detail="Username already exists")
        if await session.scalar(select(AptUser.id).where(func.lower(AptUser.email) == email)):
            raise HTTPException(status_code=409, detail="Email address is already assigned to an account")
        created = AptUser(username=payload.username, email=email, email_verified=False, password_hash=await asyncio.to_thread(hash_password, payload.password), role=payload.role)
        session.add(created)
        await session.flush()
        await append_apt_audit(session, "user.created", {"created_user_id": str(created.id), "created_username": created.username, "created_role": created.role, "email": _mask_email(email)}, actor=user)
        await session.commit()
    return {"id": str(created.id), "username": created.username, "role": created.role, "email": _mask_email(email)}


def _mask_email(email: str | None) -> str:
    if not email or "@" not in email:
        return "Not configured"
    name, domain = email.split("@", 1)
    visible = name[:1] if name else "*"
    return f"{visible}{'*' * max(2, min(8, len(name) - 1))}@{domain}"


@app.get("/api/intelligence/apt/users")
async def apt_list_users(user: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    require_apt_role(user, {"admin"})
    async with AsyncSessionFactory() as session:
        users = list((await session.scalars(select(AptUser).order_by(AptUser.created_at.desc()))).all())
        return {"items": [{"id": str(item.id), "username": item.username, "email": _mask_email(item.email), "email_verified": item.email_verified, "role": item.role, "active": item.active, "created_at": item.created_at.isoformat()} for item in users]}


@app.post("/api/intelligence/apt/users/{user_id}/deactivate")
async def apt_deactivate_user(user_id: uuid.UUID, user: AptUser = Depends(current_apt_user)) -> dict[str, str]:
    require_apt_role(user, {"admin"})
    if user_id == user.id:
        raise HTTPException(status_code=409, detail="An administrator cannot deactivate their own account")
    async with AsyncSessionFactory() as session:
        target = await session.get(AptUser, user_id)
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        target.active = False
        await session.execute(delete(AptSession).where(AptSession.user_id == target.id))
        await append_apt_audit(session, "user.deactivated", {"target_user_id": str(target.id), "target_username": target.username}, actor=user)
        await session.commit()
    return {"status": "deactivated", "username": target.username}


@app.get("/api/intelligence/apt/groups")
async def apt_group_profiles(_: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(lambda: json.loads(FALSE_FLAG_PROFILES_PATH.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=503, detail="ATT&CK group catalog is unavailable") from error


@app.post("/api/intelligence/apt/cases")
async def apt_create_case(payload: AptCaseCreateRequest, user: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    require_apt_role(user, {"analyst", "reviewer", "admin"})
    records = [record.model_dump(mode="json") for record in payload.evidence_records]
    evidence_added_at = datetime.now(timezone.utc).isoformat()
    for record in records:
        record["added_by"] = {"id": str(user.id), "username": user.username}
        record["added_at_utc"] = evidence_added_at
    techniques = sorted({record["technique_id"].upper() for record in records})
    if any(date.fromisoformat(record["observed_date"]) > date.today() for record in records):
        raise HTTPException(status_code=422, detail="Evidence observation dates cannot be in the future")
    if {record["technique_id"] for record in records} != set(techniques):
        raise HTTPException(status_code=422, detail="Every technique needs at least one complete evidence record")
    try:
        data = await asyncio.to_thread(lambda: json.loads(FALSE_FLAG_PROFILES_PATH.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=503, detail="ATT&CK catalog unavailable") from error
    profiles = data.get("profiles", [])
    known_techniques = {technique for profile in profiles for technique in profile.get("techniques", [])}
    unknown = sorted(set(techniques) - known_techniques)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Techniques are not in the pinned catalog: {', '.join(unknown)}")
    if payload.claimed_attack_id and not any(profile.get("attack_id") == payload.claimed_attack_id for profile in profiles):
        raise HTTPException(status_code=422, detail="Claimed group is not in the pinned catalog")
    comparison = compare_claim_to_profiles(payload.claimed_attack_id, techniques, profiles, records)
    comparison["catalog_version"] = data.get("version", "unknown")
    comparison["catalog_retrieved_at_utc"] = data.get("retrieved_at_utc")
    async with AsyncSessionFactory() as session:
        case = AptReviewCase(
            title=payload.title.strip(), claimed_attack_id=payload.claimed_attack_id,
            observed_techniques=techniques, evidence_records=records, comparison=comparison,
            catalog_version=data.get("version", "unknown"), catalog_retrieved_at=data.get("retrieved_at_utc", "unknown"),
            created_by=user.id,
        )
        session.add(case)
        await session.flush()
        await append_apt_audit(session, "case.created", {"title": case.title, "claimed_attack_id": case.claimed_attack_id, "observed_techniques": techniques, "evidence_records": records, "catalog_version": case.catalog_version, "catalog_retrieved_at": case.catalog_retrieved_at, "comparison": comparison}, actor=user, case_id=case.id)
        await session.commit()
        await session.refresh(case)
        return serialize_apt_case(case)


@app.get("/api/intelligence/apt/cases")
async def apt_list_cases(status: str | None = Query(default=None, pattern=r"^(open|in_review|closed)$"), limit: int = Query(default=50, ge=1, le=200), user: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    async with AsyncSessionFactory() as session:
        statement = select(AptReviewCase).order_by(AptReviewCase.updated_at.desc()).limit(limit)
        if status:
            statement = statement.where(AptReviewCase.status == status)
        rows = list((await session.scalars(statement)).all())
        return {"items": [serialize_apt_case(row) for row in rows], "count": len(rows), "viewer_role": user.role}


@app.get("/api/intelligence/apt/cases/{case_id}")
async def apt_get_case(case_id: uuid.UUID, user: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    async with AsyncSessionFactory() as session:
        case = await session.get(AptReviewCase, case_id)
        if not case:
            raise HTTPException(status_code=404, detail="APT review case not found")
        return serialize_apt_case(case)


@app.get("/api/intelligence/apt/cases/{case_id}/audit")
async def apt_case_audit(case_id: uuid.UUID, user: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    require_apt_role(user, {"reviewer", "admin"})
    async with AsyncSessionFactory() as session:
        if not await session.get(AptReviewCase, case_id):
            raise HTTPException(status_code=404, detail="APT review case not found")
        events = list((await session.scalars(select(AptAuditEvent).where(AptAuditEvent.case_id == case_id).order_by(AptAuditEvent.created_at.asc()))).all())
        return {"items": [{"id": str(event.id), "event_type": event.event_type, "actor_id": str(event.actor_id) if event.actor_id else None, "payload": event.payload, "created_at": event.created_at.isoformat(), "previous_hash": event.previous_hash, "event_hash": event.event_hash} for event in events]}


@app.post("/api/intelligence/apt/cases/{case_id}/review")
async def apt_review_case(case_id: uuid.UUID, payload: AptCaseReviewRequest, user: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    require_apt_role(user, {"reviewer", "admin"})
    label_fields = [payload.independently_labeled_group_id, payload.independent_label_source_url, payload.case_family, payload.evaluation_split]
    if any(label_fields) and not all(label_fields):
        raise HTTPException(status_code=422, detail="Independent benchmark labels require group, source URL, case family, and split together")
    async with AsyncSessionFactory() as session:
        case = await session.get(AptReviewCase, case_id, with_for_update=True)
        if not case:
            raise HTTPException(status_code=404, detail="APT review case not found")
        if case.created_by == user.id:
            raise HTTPException(status_code=403, detail="A separate reviewer must review the case")
        if case.independently_labeled_group_id:
            raise HTTPException(409, detail="This benchmark case is frozen")
        if payload.independently_labeled_group_id:
            if not urlparse(str(payload.independent_label_source_url)).netloc:
                raise HTTPException(status_code=422, detail="Independent label needs an absolute public source URL")
            payload.case_family = await protect_split(session, AptReviewCase, payload.case_family, payload.evaluation_split)
            if not any(item.get("attack_id") == payload.independently_labeled_group_id for item in json.loads(FALSE_FLAG_PROFILES_PATH.read_text(encoding="utf-8")).get("profiles", [])):
                raise HTTPException(status_code=422, detail="Independent label group is absent from the pinned catalog")
        before = {"status": case.status, "review_decision": case.review_decision, "review_note": case.review_note}
        case.status = payload.status
        case.review_decision = payload.decision
        case.review_note = payload.note
        case.reviewed_by = user.id
        case.reviewed_at = datetime.now(timezone.utc)
        case.independently_labeled_group_id = payload.independently_labeled_group_id
        case.independent_label_source_url = str(payload.independent_label_source_url) if payload.independent_label_source_url else None
        case.case_family = payload.case_family.strip() if payload.case_family else None
        case.evaluation_split = payload.evaluation_split
        case.updated_at = datetime.now(timezone.utc)
        await append_apt_audit(session, "case.reviewed", {"before": before, "decision": payload.decision, "status": payload.status, "note": payload.note, "independently_labeled_group_id": case.independently_labeled_group_id, "independent_label_source_url": case.independent_label_source_url, "case_family": case.case_family, "evaluation_split": case.evaluation_split}, actor=user, case_id=case.id)
        await session.commit()
        await session.refresh(case)
        return serialize_apt_case(case)


@app.get("/api/intelligence/apt/evaluation")
async def apt_evaluation_report(_: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    async with AsyncSessionFactory() as session:
        cases = list((await session.scalars(select(AptReviewCase).where(AptReviewCase.evaluation_split == "test", AptReviewCase.independently_labeled_group_id.is_not(None)))).all())
    grouped: dict[str, list[AptReviewCase]] = {}
    for case in cases:
        grouped.setdefault(case.catalog_version, []).append(case)
    reports = []
    for version, rows in sorted(grouped.items()):
        evaluated = []
        for case in rows:
            ranked = case.comparison.get("ranked_profiles", [])
            rank = next((index + 1 for index, item in enumerate(ranked) if item.get("attack_id") == case.independently_labeled_group_id), None)
            abstained = case.comparison.get("disposition") in {"insufficient_ttp_evidence", "no_documented_profile_overlap"}
            evaluated.append({"case_id": str(case.id), "case_family": case.case_family, "label": case.independently_labeled_group_id, "predicted_top1": ranked[0].get("attack_id") if ranked else None, "rank": rank, "abstained": abstained})
        n = len(evaluated)
        rankable = [item for item in evaluated if not item["abstained"]]
        hits1 = sum(item["rank"] == 1 for item in evaluated)
        hits3 = sum(item["rank"] is not None and item["rank"] <= 3 for item in evaluated)
        hits10 = sum(item["rank"] is not None and item["rank"] <= 10 for item in evaluated)
        reports.append({"catalog_version": version, "independent_test_cases": n, "case_families": len({item["case_family"] for item in evaluated}), "top1_recall": round(hits1 / n, 4) if n else None, "top3_recall": round(hits3 / n, 4) if n else None, "top10_recall": round(hits10 / n, 4) if n else None, "precision_at_1": round(hits1 / n, 4) if n else None, "precision_at_3": round(hits3 / (3 * n), 4) if n else None, "precision_at_10": round(hits10 / (10 * n), 4) if n else None, "mean_reciprocal_rank": round(sum(1 / item["rank"] for item in evaluated if item["rank"]) / n, 4) if n else None, "abstention_rate": round(sum(item["abstained"] for item in evaluated) / n, 4) if n else None, "rankable_cases": len(rankable), "errors": [item for item in evaluated if item["rank"] != 1]})
    return {"status": "not_enough_independent_test_cases" if not cases else "descriptive_metrics_only", "metrics_are_not_calibrated": True, "reports_by_catalog_version": reports, "minimum_case_count_for_claims": 100, "warning": "No accuracy claim is supported until the test set is independently labeled, campaign-separated, sufficiently sized, and reviewed for source/label quality."}


@app.get("/api/intelligence/darkweb/claims")
async def list_darkweb_claims(
    limit: int = Query(default=100, ge=1, le=500),
    review_status: Literal["pending", "reviewed"] | None = None,
    user: AptUser = Depends(current_apt_user),
) -> dict[str, Any]:
    async with AsyncSessionFactory() as session:
        statement = select(DarkWebClaim).order_by(DarkWebClaim.created_at.desc()).limit(limit)
        if review_status:
            statement = statement.where(DarkWebClaim.review_status == review_status)
        items = list((await session.scalars(statement)).all())
        user_ids = {item.created_by for item in items} | {item.reviewed_by for item in items if item.reviewed_by} | {item.independent_labeled_by for item in items if item.independent_labeled_by}
        users = list((await session.scalars(select(AptUser).where(AptUser.id.in_(user_ids)))).all()) if user_ids else []
        usernames = {item.id: item.username for item in users}
    return {"items": [serialize_darkweb_claim(item, created_by_username=usernames.get(item.created_by), reviewed_by_username=usernames.get(item.reviewed_by), independent_labeled_by_username=usernames.get(item.independent_labeled_by)) for item in items], "count": len(items), "viewer_role": user.role}


@app.post("/api/intelligence/darkweb/claims", status_code=201)
async def create_darkweb_claim(
    payload: DarkWebClaimCreateRequest,
    user: AptUser = Depends(current_apt_user),
) -> dict[str, Any]:
    require_apt_role(user, {"analyst", "reviewer", "admin"})
    observed_at = payload.observed_at
    if observed_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="Observation time must include a timezone")
    if observed_at > datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Observation time cannot be in the future")
    claim = DarkWebClaim(
        claim_summary=payload.claim_summary, source_name=payload.source_name.strip(),
        source_reference=str(payload.source_reference), observed_at=observed_at.astimezone(timezone.utc),
        provenance_notes=payload.provenance_notes, source_quality=payload.source_quality,
        independent_corroboration_count=len(external_hosts(payload.source_reference, payload.corroboration_references)),
        corroboration_references=[str(item) for item in payload.corroboration_references],
        internal_consistency=payload.internal_consistency, recency_assessment=payload.recency_assessment,
        proposed_outcome="inconclusive", created_by=user.id,
    )
    async with AsyncSessionFactory() as session:
        session.add(claim)
        await session.flush()
        await append_apt_audit(session, "darkweb.claim.created", {
            "claim_id": str(claim.id), "claim_summary": claim.claim_summary,
            "source_name": claim.source_name, "source_reference": claim.source_reference,
            "observed_at": claim.observed_at.isoformat(), "source_quality": claim.source_quality,
        }, actor=user)
        await session.commit()
        await session.refresh(claim)
        return serialize_darkweb_claim(claim, created_by_username=user.username)


@app.post("/api/intelligence/darkweb/claims/{claim_id}/review")
async def review_darkweb_claim(
    claim_id: uuid.UUID, payload: DarkWebClaimReviewRequest,
    user: AptUser = Depends(current_apt_user),
) -> dict[str, Any]:
    require_apt_role(user, {"reviewer", "admin"})
    async with AsyncSessionFactory() as session:
        claim = await session.get(DarkWebClaim, claim_id, with_for_update=True)
        if not claim:
            raise HTTPException(status_code=404, detail="Dark-web claim not found")
        if claim.independent_label or claim.review_status == "reviewed":
            raise HTTPException(409, detail="A review is already recorded. Refresh the register.")
        if payload.outcome == "corroborated" and not external_hosts(claim.source_reference, claim.corroboration_references):
            raise HTTPException(422, detail="Cite a separate reporting host and explain its independence before choosing corroborated")
        before = {"outcome": claim.proposed_outcome, "review_status": claim.review_status}
        claim.proposed_outcome = payload.outcome
        claim.review_status = "reviewed"
        claim.review_note = payload.note
        claim.reviewed_by = user.id
        claim.reviewed_at = datetime.now(timezone.utc)
        await append_apt_audit(session, "darkweb.claim.reviewed", {
            "claim_id": str(claim.id), "before": before, "outcome": claim.proposed_outcome,
            "review_note": claim.review_note,
        }, actor=user)
        creator = await session.get(AptUser, claim.created_by)
        await session.commit()
        await session.refresh(claim)
        return serialize_darkweb_claim(claim, created_by_username=creator.username if creator else None, reviewed_by_username=user.username)


@app.post("/api/intelligence/darkweb/claims/{claim_id}/benchmark-label")
async def label_darkweb_claim_independently(
    claim_id: uuid.UUID, payload: DarkWebBenchmarkLabelRequest,
    user: AptUser = Depends(current_apt_user),
) -> dict[str, Any]:
    require_apt_role(user, {"reviewer", "admin"})
    async with AsyncSessionFactory() as session:
        claim = await session.get(DarkWebClaim, claim_id, with_for_update=True)
        if not claim:
            raise HTTPException(status_code=404, detail="Dark-web claim not found")
        if claim.review_status != "reviewed" or claim.reviewed_by is None:
            raise HTTPException(status_code=409, detail="An analyst must assess the claim before a benchmark label is added")
        if user.id in {claim.created_by, claim.reviewed_by}:
            raise HTTPException(status_code=403, detail="Independent benchmark labels must be added by someone other than the submitter and assessing analyst")
        if claim.independent_label:
            raise HTTPException(409, detail="This evaluation label is already frozen")
        payload.case_family = await protect_split(session, DarkWebClaim, payload.case_family, payload.evaluation_split)
        before = {"independent_label": claim.independent_label, "evaluation_split": claim.evaluation_split, "case_family": claim.case_family}
        claim.independent_label = payload.independent_label
        claim.independent_label_source = str(payload.independent_label_source)
        claim.independent_labeled_by = user.id
        claim.evaluation_split = payload.evaluation_split
        claim.case_family = payload.case_family.strip()
        await append_apt_audit(session, "darkweb.claim.independently_labeled", {
            "claim_id": str(claim.id), "before": before, "independent_label": claim.independent_label,
            "independent_label_source": claim.independent_label_source,
            "evaluation_split": claim.evaluation_split, "case_family": claim.case_family,
        }, actor=user)
        creator = await session.get(AptUser, claim.created_by)
        reviewer = await session.get(AptUser, claim.reviewed_by)
        await session.commit()
        await session.refresh(claim)
        result = serialize_darkweb_claim(claim, created_by_username=creator.username if creator else None, reviewed_by_username=reviewer.username if reviewer else None)
        result["independent_labeled_by_username"] = user.username
        return result


@app.get("/api/intelligence/darkweb/evaluation")
async def darkweb_evaluation(_: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    async with AsyncSessionFactory() as session:
        cases = list((await session.scalars(select(DarkWebClaim).where(
            DarkWebClaim.review_status == "reviewed", DarkWebClaim.evaluation_split == "test",
            DarkWebClaim.independent_label.is_not(None), DarkWebClaim.independent_labeled_by.is_not(None),
            DarkWebClaim.independent_labeled_by != DarkWebClaim.reviewed_by,
            DarkWebClaim.independent_labeled_by != DarkWebClaim.created_by,
        ))).all())
    count = len(cases)
    matches = sum(case.proposed_outcome == case.independent_label for case in cases)
    false_positives = sum(case.proposed_outcome == "corroborated" and case.independent_label != "corroborated" for case in cases)
    false_negatives = sum(case.proposed_outcome != "corroborated" and case.independent_label == "corroborated" for case in cases)
    return {
        "status": "not_enough_independent_test_cases" if not count else "descriptive_metrics_only",
        "independent_test_cases": count, "case_families": len({case.case_family for case in cases}),
        "outcome_agreement": round(matches / count, 4) if count else None,
        "false_positive_corroboration_calls": false_positives,
        "false_negative_corroboration_calls": false_negatives,
        "cases": [{"id": str(case.id), "outcome": case.proposed_outcome, "independent_label": case.independent_label, "case_family": case.case_family} for case in cases],
        "warning": "This evaluates analyst-assigned outcomes, not an automated detector. Do not report performance until the held-out cases are independently labeled, campaign-separated, and adequately sized.",
    }


@app.get("/api/intelligence/apt/audit/verify")
async def apt_verify_audit_chain(user: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    require_apt_role(user, {"reviewer", "admin"})
    async with AsyncSessionFactory() as session:
        events = list((await session.scalars(select(AptAuditEvent).order_by(AptAuditEvent.created_at.asc(), AptAuditEvent.id.asc()))).all())
    expected_previous = "0" * 64
    for index, event in enumerate(events):
        envelope = {"id": str(event.id), "event_type": event.event_type, "case_id": str(event.case_id) if event.case_id else None, "actor_id": str(event.actor_id) if event.actor_id else None, "payload": event.payload, "created_at": event.created_at.isoformat(), "previous_hash": expected_previous}
        digest = hashlib.sha256(json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
        if event.previous_hash != expected_previous or not hmac.compare_digest(digest, event.event_hash):
            return {"verified": False, "first_invalid_event": index, "event_count": len(events)}
        expected_previous = event.event_hash
    return {"verified": True, "event_count": len(events), "head_hash": expected_previous}


@app.get("/api/intelligence/false-flag/signals")
async def false_flag_signals() -> dict[str, Any]:
    """Return the proposal's eight dimensions and their transparent heuristic settings."""
    return {
        "items": list(SIGNALS),
        "minimum_coverage_for_dampening": 0.5,
        "score_is_probability": False,
    }


@app.get("/api/intelligence/false-flag/cases")
async def false_flag_cases() -> dict[str, Any]:
    """Return locally curated, source-linked public APT deception case records."""
    try:
        return await asyncio.to_thread(
            lambda: json.loads(FALSE_FLAG_CASEBOOK_PATH.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=503, detail="Public casebook is unavailable") from error


@app.get("/api/intelligence/false-flag/groups")
async def false_flag_group_profiles(_: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    """Return the latest locally synced, source-linked ATT&CK group profiles."""
    try:
        data = await asyncio.to_thread(
            lambda: json.loads(FALSE_FLAG_PROFILES_PATH.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=503,
            detail="ATT&CK group catalog is unavailable; run common/sync_attack_profiles.py",
        ) from error
    return data


@app.post("/api/intelligence/false-flag/claim-consistency")
async def false_flag_claim_consistency(payload: ClaimConsistencyRequest, _: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    """Compare reported TTP IDs with public ATT&CK patterns; never attribute."""
    techniques = sorted(set(value.upper().strip() for value in payload.observed_techniques))
    if any(not ATTACK_ID.fullmatch(value) for value in techniques):
        raise HTTPException(status_code=422, detail="Techniques must be ATT&CK IDs like T1059 or T1059.001")
    records = [record.model_dump(mode="json") for record in payload.evidence_records]
    record_techniques = {record["technique_id"].upper() for record in records}
    if record_techniques != set(techniques):
        raise HTTPException(status_code=422, detail="Every observed technique must have a source URL, title, supporting excerpt, source tier, and observation date")
    if any(date.fromisoformat(record["observed_date"]) > date.today() for record in records):
        raise HTTPException(status_code=422, detail="Evidence observation dates cannot be in the future")
    try:
        data = await asyncio.to_thread(
            lambda: json.loads(FALSE_FLAG_PROFILES_PATH.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=503, detail="ATT&CK group catalog is unavailable") from error
    profiles = data.get("profiles", [])
    by_group_id = {item.get("attack_id", "").upper(): item for item in profiles}
    if payload.claimed_attack_id.upper() not in by_group_id:
        raise HTTPException(status_code=404, detail="Claimed group is not in the current profile catalog")
    known_techniques = {
        technique
        for profile in profiles
        for technique in profile.get("techniques", [])
    }
    unknown_techniques = sorted(set(techniques) - known_techniques)
    if unknown_techniques:
        raise HTTPException(
            status_code=422,
            detail=f"Techniques are absent from the loaded group-profile snapshot: {', '.join(unknown_techniques)}",
        )
    if any(urlparse(ref).scheme not in {"http", "https"} or not urlparse(ref).netloc for ref in refs):
        raise HTTPException(status_code=422, detail="Evidence references must be absolute HTTP or HTTPS URLs")
    try:
        result = compare_claim_to_profiles(payload.claimed_attack_id.upper(), techniques, profiles, records)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    result["evidence_records"] = records
    result["catalog_source"] = data.get("source_url")
    result["catalog_retrieved_at_utc"] = data.get("retrieved_at_utc")
    return result


@app.post("/api/intelligence/false-flag/assess")
async def false_flag_assessment(payload: FalseFlagAssessmentRequest, _: AptUser = Depends(current_apt_user)) -> dict[str, Any]:
    """Score only explicitly supplied evidence; no identity inference or persistence."""
    valid_ids = {item["id"] for item in SIGNALS}
    observations = [item.model_dump() for item in payload.observations]
    ids = [item["signal_id"] for item in observations]
    if any(signal_id not in valid_ids for signal_id in ids):
        raise HTTPException(status_code=422, detail="Unknown signal_id")
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=422, detail="Each signal may appear only once")
    for item in observations:
        if item["direction"] != "unknown" and not item["evidence_refs"]:
            raise HTTPException(
                status_code=422,
                detail=f"Evidence reference required for {item['signal_id']}",
            )
        if item["direction"] in {"supports_deception", "supports_consistency"}:
            if item["independent_sources"] < 1 or item["source_reliability"] <= 0:
                raise HTTPException(
                    status_code=422,
                    detail=f"A scored finding needs at least one cited source and nonzero reliability for {item['signal_id']}",
                )
    return assess_false_flag({
        "observations": observations,
        "ttp_match_score": payload.ttp_match_score,
    })


def _request_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 8) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = UrlRequest(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data else "GET",
    )
    with urlopen(request, timeout=timeout) as response:  # nosec B310: fixed Compose URLs
        return json.loads(response.read().decode("utf-8"))


async def _upstream_json(url: str, payload: dict[str, Any] | None = None) -> Any:
    try:
        return await asyncio.to_thread(_request_json, url, payload)
    except (URLError, TimeoutError, ValueError, OSError) as error:
        raise HTTPException(status_code=502, detail="Upstream collector unavailable") from error


def _legacy_row(message: CollectedMessage) -> dict[str, Any]:
    metadata = message.metadata_ or {}
    return {
        "id": f"redtraces-{message.id}",
        "channel": message.source,
        "message_id": metadata.get("message_id"),
        "detected_domains": metadata.get("iocs", {}).get("domains", []),
        "detected_entities": [],
        "text": message.raw_text,
        "message_date": message.posted_at.isoformat() if message.posted_at else message.collected_at.isoformat(),
        "processed_at": message.collected_at.isoformat(),
        "severity": "info",
        "pipeline": "redtraces-core",
        "ioc_count": metadata.get("ioc_count", 0),
    }


async def _core_telegram_rows(keyword: str = "", limit: int = 1000) -> list[dict[str, Any]]:
    clauses = [CollectedMessage.platform == "telegram"]
    if keyword.strip():
        clauses.append(CollectedMessage.raw_text.ilike(f"%{keyword.strip()}%"))
    query = (
        select(CollectedMessage)
        .where(*clauses)
        .order_by(func.coalesce(CollectedMessage.posted_at, CollectedMessage.collected_at).desc())
        .limit(limit)
    )
    async with AsyncSessionFactory() as session:
        return [_legacy_row(row) for row in (await session.scalars(query)).all()]


@app.get("/leaks")
async def telegram_leaks(limit: int = Query(default=1000, ge=1, le=1000)) -> list[dict[str, Any]]:
    """Primary Telegram dashboard API, combining both retained collectors."""
    core_rows = await _core_telegram_rows(limit=limit)
    try:
        legacy_rows = await _upstream_json(f"{LEGACY_TELEGRAM_API}/leaks?limit={limit}")
    except HTTPException:
        legacy_rows = []
    return [*core_rows, *legacy_rows][:limit]


@app.get("/search-leaks")
async def search_telegram_leaks(keyword: str = Query(min_length=1, max_length=200)) -> list[dict[str, Any]]:
    core_rows = await _core_telegram_rows(keyword=keyword)
    try:
        legacy_rows = await _upstream_json(
            f"{LEGACY_TELEGRAM_API}/search-leaks?{urlencode({'keyword': keyword})}"
        )
    except HTTPException:
        legacy_rows = []
    return [*core_rows, *legacy_rows]


@app.get("/channels")
async def telegram_channels() -> list[dict[str, Any]]:
    configured = [item.strip().lstrip("@") for item in os.getenv("TELEGRAM_CHANNELS", "").split(",") if item.strip()]
    core_channels = [{"id": f"core-{item}", "channel_id": item, "title": item, "handle": item, "pipeline": "redtraces-core"} for item in configured]
    try:
        legacy_channels = await _upstream_json(f"{LEGACY_TELEGRAM_API}/channels")
    except HTTPException:
        legacy_channels = []
    return [*core_channels, *legacy_channels]


@app.get("/accounts")
async def telegram_accounts() -> list[dict[str, Any]]:
    try:
        return await _upstream_json(f"{LEGACY_TELEGRAM_API}/accounts")
    except HTTPException:
        return [{"session_name": "redtraces-telegram", "status": "standby", "note": "Configure credentials and approved channels in .env."}]


@app.get("/source-assessments")
async def telegram_source_assessments() -> Any:
    return await _upstream_json(f"{LEGACY_TELEGRAM_API}/source-assessments")


class TelegramAssessment(BaseModel):
    handle: str = Field(pattern=r"^@?[a-zA-Z0-9_]{5,32}$")
    join_if_relevant: bool = Field(default=False, strict=True)


@app.post("/qualify-channel")
async def telegram_qualification(payload: TelegramAssessment) -> Any:
    try:
        return await asyncio.to_thread(
            _request_json, f"{LEGACY_TELEGRAM_API}/qualify-channel", payload.model_dump(), 160
        )
    except HTTPError as exc:
        code = exc.code if exc.code in (400, 403, 409, 422, 429) else 502
        raise HTTPException(code, "Channel assessment could not complete") from exc
    except (URLError, TimeoutError, ValueError, OSError) as exc:
        raise HTTPException(502, "Telegram assessment unavailable") from exc


@app.get("/api/telegram/collector-history")
async def telegram_collector_history(before_id: int | None = Query(None, gt=0)) -> Any:
    # The PostgreSQL records arrive through /api/messages. Keep this cursor independent.
    page = f"{LEGACY_TELEGRAM_API}/leaks?limit=500"
    if before_id is not None:
        page += f"&before_id={before_id}"
    rows = await _upstream_json(page)
    if not isinstance(rows, list) or (
        before_id is not None and any(row["id"] >= before_id for row in rows)
    ):
        raise HTTPException(502, "Collector cursor did not advance")
    return {"items": rows, "next_id": rows[-1]["id"] if len(rows) == 500 else None}


@app.post("/add-channel")
async def add_telegram_channel(payload: dict[str, str]) -> Any:
    """Retain existing channel management through the legacy local monitor."""
    link = (payload.get("link") or "").strip()
    if not link:
        raise HTTPException(status_code=422, detail="link is required")
    return await _upstream_json(f"{LEGACY_TELEGRAM_API}/add-channel", {"link": link})


@app.get("/api/public/messages")
async def public_messages(
    platform: str = Query(default="telegram"),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    """Read-only public gateway for locally running CTI collectors."""
    requested = platform.strip().lower()
    if requested == "telegram":
        items = await telegram_leaks(limit=limit)
    elif requested in {"reddit", "darkweb", "autodiscovery"}:
        # These records already live in the RedTraces PostgreSQL store. Do not
        # proxy through the obsolete redtracesai-api-1 container alias.
        async with AsyncSessionFactory() as session:
            rows = list((await session.scalars(
                select(CollectedMessage)
                .where(CollectedMessage.platform == requested)
                .order_by(CollectedMessage.collected_at.desc())
                .limit(limit)
            )).all())
            items = [serialize_message(row) for row in rows]
    elif requested in PUBLIC_UPSTREAMS:
        upstream = await _upstream_json(PUBLIC_UPSTREAMS[requested])
        if isinstance(upstream, dict):
            items = upstream.get("items", upstream.get("alerts", []))
        else:
            items = upstream
        items = items if isinstance(items, list) else []
    else:
        raise HTTPException(status_code=422, detail="platform must be telegram, reddit, darkweb, autodiscovery, twitter, facebook, instagram, or forums")
    return {"platform": requested, "items": items[:limit], "total": len(items)}


@app.get("/api/public/health")
async def public_health() -> dict[str, str]:
    result = {"telegram": "ok"}
    for platform, endpoint in PUBLIC_UPSTREAMS.items():
        if platform == "reddit":
            result[platform] = "ok"  # persisted records are served directly from PostgreSQL
            continue
        try:
            await _upstream_json(endpoint)
            result[platform] = "ok"
        except HTTPException:
            result[platform] = "unavailable"
    return result


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


class IOCReputationRequest(BaseModel):
    kind: Literal["ip", "url"]
    value: str = Field(min_length=1, max_length=2048)


@app.post("/api/intelligence/ioc-reputation")
async def ioc_reputation(payload: IOCReputationRequest) -> dict[str, Any]:
    try:
        return await enrich_one(payload.kind, payload.value)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/intelligence/ioc-reputation/providers")
async def ioc_provider_status() -> dict[str, Any]:
    return {"providers": reputation_configuration(),
            "automatic": reputation_enabled("IOC_AUTO_ENRICH_ENABLED"),
            "auto_urls": reputation_enabled("IOC_AUTO_URLS_ENABLED"),
            "auto_external_ips": reputation_enabled("IOC_AUTO_EXTERNAL_IPS"),
            "interval_seconds": interval_seconds()}


@app.get('/api/intelligence/ioc-reputation/history')
async def ioc_reputation_history(limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
    async with AsyncSessionFactory() as session:
        rows = list((await session.scalars(select(IocLookupHistory).order_by(IocLookupHistory.created_at.desc()).limit(limit))).all())
    return {'items': [{'id': str(row.id), 'created_at': row.created_at.isoformat(), **row.result} for row in rows]}


@app.get("/health/ready")
async def readiness() -> dict[str, Any]:
    """Readiness verifies the database and the pinned local ATT&CK snapshot."""
    try:
        async with AsyncSessionFactory() as session:
            await session.execute(text("SELECT 1"))
        catalog = await asyncio.to_thread(lambda: json.loads(FALSE_FLAG_PROFILES_PATH.read_text(encoding="utf-8")))
        if catalog.get("version") != "20.0" or not catalog.get("profiles"):
            raise ValueError("catalog is not the expected ATT&CK v20.0 snapshot")
    except Exception as error:
        raise HTTPException(status_code=503, detail="APT review dependencies are not ready") from error
    return {"status": "ready", "database": "ok", "attack_catalog_version": catalog["version"], "profile_count": len(catalog["profiles"])}


@app.get("/api/messages")
async def messages(
    platform: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=15000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    filters = []
    if platform:
        filters.append(CollectedMessage.platform == platform)

    count_query = select(func.count(CollectedMessage.id)).where(*filters)
    rows_query = (
        select(CollectedMessage)
        .where(*filters)
        .order_by(
            func.coalesce(
                CollectedMessage.posted_at, CollectedMessage.collected_at
            ).desc(),
            CollectedMessage.collected_at.desc(),
            CollectedMessage.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    async with AsyncSessionFactory() as session:
        total = int(await session.scalar(count_query) or 0)
        rows = list((await session.scalars(rows_query)).all())

    return {
        "items": [serialize_message(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/stats")
async def stats(platform: str | None = Query(default=None)) -> dict[str, int]:
    filters = []
    if platform:
        filters.append(CollectedMessage.platform == platform)
    last_hour = datetime.now(timezone.utc) - timedelta(hours=1)

    async with AsyncSessionFactory() as session:
        total = await session.scalar(
            select(func.count(CollectedMessage.id)).where(*filters)
        )
        recent = await session.scalar(
            select(func.count(CollectedMessage.id)).where(
                *filters, CollectedMessage.collected_at >= last_hour
            )
        )
        channels = await session.scalar(
            select(func.count(func.distinct(CollectedMessage.source))).where(*filters)
        )

    return {
        "total": int(total or 0),
        "last_hour": int(recent or 0),
        "unique_channels": int(channels or 0),
    }


@app.get("/api/layer2/metrics")
async def layer2_metrics() -> dict[str, Any]:
    """Expose non-content Layer 2 counters for the dashboard."""
    url = os.getenv("REDIS_URL", "").strip()
    empty: dict[str, Any] = {
        "available": False,
        "processed": 0,
        "accepted": 0,
        "rejected": 0,
        "languages": {},
        "detectors": {},
        "reasons": {},
        "ai": {"relevant": 0, "low_relevance": 0},
        "relevance_model": await ai_status(),
    }
    if not url:
        return empty
    client = redis.from_url(url, decode_responses=True)
    try:
        raw = await client.hgetall("redtraces:layer2:metrics")
    except redis.RedisError:
        return empty
    finally:
        await client.aclose()

    result = {**empty, "available": True}
    for key, value in raw.items():
        count = int(value)
        if key.startswith("language:"):
            result["languages"][key.removeprefix("language:")] = count
        elif key.startswith("detector:"):
            result["detectors"][key.removeprefix("detector:")] = count
        elif key.startswith("reason:"):
            result["reasons"][key.removeprefix("reason:")] = count
        elif key.startswith("ai:"):
            result["ai"][key.removeprefix("ai:")] = count
        elif key in {"processed", "accepted", "rejected"}:
            result[key] = count
    return result


app.include_router(relevance_router)


def _sqlite_items(query: str, parameters: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    if not STIX_STORE_PATH.is_file():
        return []
    connection = sqlite3.connect(STIX_STORE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute(query, parameters).fetchall()]
    except sqlite3.OperationalError:
        return []
    finally:
        connection.close()


@app.get("/api/intelligence/iocs")
async def intelligence_iocs(
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Expose normalized STIX-store IOCs without returning large raw bundles."""
    rows = await asyncio.to_thread(
        _sqlite_items,
        """
        SELECT stix_id, ioc_value, ioc_type, source_id,
               first_seen, last_seen, sighting_count
        FROM iocs
        ORDER BY last_seen DESC, ioc_type, ioc_value
        LIMIT ? OFFSET ?
        """,
        (limit, offset),
    )
    count_rows = await asyncio.to_thread(
        _sqlite_items, "SELECT COUNT(*) AS total FROM iocs"
    )
    return {
        "items": rows,
        "total": int(count_rows[0]["total"]) if count_rows else 0,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/artifacts")
async def artifacts() -> dict[str, list[dict[str, Any]]]:
    """List generated STIX, Sigma, and YARA artifacts from fixed output paths."""
    definitions = (
        ("stix", OUTPUT_DIRECTORY / "stix_bundles", "*.json", "validated bundle"),
        ("sigma", OUTPUT_DIRECTORY / "sigma_rules", "*.yml", "generated Sigma YAML"),
        ("yara", OUTPUT_DIRECTORY / "yara_rules", "*.yar", "compiled YARA file"),
    )
    items: list[dict[str, Any]] = []
    for artifact_type, directory, pattern, status in definitions:
        if not directory.is_dir():
            continue
        for path in directory.glob(pattern):
            details = path.stat()
            items.append(
                {
                    "name": path.name,
                    "artifact_type": artifact_type,
                    "size_bytes": details.st_size,
                    "modified_at": datetime.fromtimestamp(
                        details.st_mtime, tz=timezone.utc
                    ).isoformat(),
                    "status": status,
                }
            )
    items.sort(key=lambda item: item["modified_at"], reverse=True)
    return {"items": items}


@app.get("/api/siem/push-log")
async def siem_push_log(
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, list[dict[str, Any]]]:
    """Return the local SIEM deployment audit without exposing credentials."""
    rows = await asyncio.to_thread(
        _sqlite_items,
        """
        SELECT id, attempted_at, siem_type, artifact_type, artifact_id,
               status, endpoint, response_code, message
        FROM siem_push_log
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    )
    return {"items": rows}


@app.get("/api/messages/stream")
async def message_stream(request: Request) -> StreamingResponse:
    """Stream newly collected Telegram rows using three-second DB polling."""

    async def events() -> AsyncIterator[str]:
        cursor_time = datetime.now(timezone.utc)
        cursor_id = None

        while not await request.is_disconnected():
            conditions = [
                CollectedMessage.platform == "telegram",
                CollectedMessage.collected_at >= cursor_time,
            ]
            if cursor_id is not None:
                conditions.append(
                    or_(
                        CollectedMessage.collected_at > cursor_time,
                        (
                            CollectedMessage.collected_at == cursor_time
                        )
                        & (CollectedMessage.id > cursor_id),
                    )
                )

            query = (
                select(CollectedMessage)
                .where(*conditions)
                .order_by(
                    CollectedMessage.collected_at.asc(),
                    CollectedMessage.id.asc(),
                )
            )
            async with AsyncSessionFactory() as session:
                rows = list((await session.scalars(query)).all())

            if rows:
                for row in rows:
                    cursor_time = row.collected_at
                    cursor_id = row.id
                    payload = json.dumps(serialize_message(row), separators=(",", ":"))
                    yield f"id: {row.id}\nevent: message\ndata: {payload}\n\n"
            else:
                yield ": heartbeat\n\n"

            await asyncio.sleep(3)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
