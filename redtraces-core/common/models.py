"""Database models shared by collectors and the API."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """Return an aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models."""


class CollectedMessage(Base):
    """A message collected from one of the supported platforms."""

    __tablename__ = "collected_messages"
    __table_args__ = (
        CheckConstraint(
            "platform IN "
            "('telegram', 'discord', 'reddit', 'darkweb', 'autodiscovery', 'x', 'facebook', 'instagram')",
            name="ck_collected_messages_platform",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(2048), nullable=False, index=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str | None] = mapped_column(String(512), nullable=True)
    url: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    posted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # "metadata" is reserved by SQLAlchemy's declarative API, so the Python
    # attribute is metadata_ while the PostgreSQL column remains "metadata".
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    attachments: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, default=list
    )


class SignalDecision(Base):
    """Append-only analyst history. Version checks prevent concurrent overwrites."""
    __tablename__ = "signal_decisions"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    signal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("collected_messages.id"), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("apt_users.id"))
    state: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class IocLookupHistory(Base):
    """Append-only provider lookup responses and the scoring policy used."""
    __tablename__ = "ioc_lookup_history"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    observable_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    observable: Mapped[str] = mapped_column(String(2048), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now(), index=True)


class AptUser(Base):
    """Local RedTraces account for analyst/reviewer access to APT cases."""

    __tablename__ = "apt_users"
    __table_args__ = (
        CheckConstraint("role IN ('analyst', 'reviewer', 'admin')", name="ck_apt_users_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    email_verified: Mapped[bool] = mapped_column(nullable=False, default=False, server_default="false")
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="analyst")
    active: Mapped[bool] = mapped_column(nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())


class AptSession(Base):
    """Opaque, revocable browser session; only a SHA-256 token hash is stored."""

    __tablename__ = "apt_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class AptEmailChallenge(Base):
    """One-time email verification codes used before creating a web session."""

    __tablename__ = "apt_email_challenges"
    __table_args__ = (
        CheckConstraint("attempt_count BETWEEN 0 AND 5", name="ck_apt_email_challenges_attempt_count"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id", ondelete="CASCADE"), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    attempt_count: Mapped[int] = mapped_column(nullable=False, default=0, server_default="0")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AptReviewCase(Base):
    """Durable evidence-to-profile analysis case, stored independently of UI state."""

    __tablename__ = "apt_review_cases"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'in_review', 'closed')", name="ck_apt_review_cases_status"),
        CheckConstraint("review_decision IS NULL OR review_decision IN ('accepted_for_triage', 'rejected', 'inconclusive')", name="ck_apt_review_cases_decision"),
        CheckConstraint("evaluation_split IS NULL OR evaluation_split IN ('development', 'test')", name="ck_apt_review_cases_split"),
        CheckConstraint("(independently_labeled_group_id IS NULL AND independent_label_source_url IS NULL AND case_family IS NULL AND evaluation_split IS NULL) OR (independently_labeled_group_id IS NOT NULL AND independent_label_source_url IS NOT NULL AND case_family IS NOT NULL AND evaluation_split IS NOT NULL)", name="ck_apt_review_cases_label_complete"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", index=True)
    claimed_attack_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    observed_techniques: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    evidence_records: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    comparison: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    catalog_version: Mapped[str] = mapped_column(String(32), nullable=False)
    catalog_retrieved_at: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now())
    review_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    independently_labeled_group_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    independent_label_source_url: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    case_family: Mapped[str | None] = mapped_column(String(240), nullable=True, index=True)
    evaluation_split: Mapped[str | None] = mapped_column(String(16), nullable=True)


class AptAuditEvent(Base):
    """Append-only application audit event with a verifiable global hash chain."""

    __tablename__ = "apt_audit_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_review_cases.id"), nullable=True, index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now(), index=True)


class DarkWebClaim(Base):
    """Metadata-only record for reviewing a public dark-web breach claim."""

    __tablename__ = "darkweb_claims"
    __table_args__ = (
        CheckConstraint(
            "proposed_outcome IN ('corroborated', 'plausible_but_unverified', "
            "'likely_recycled_or_inconsistent', 'inconclusive')",
            name="ck_darkweb_claims_outcome",
        ),
        CheckConstraint("review_status IN ('pending', 'reviewed')", name="ck_darkweb_claims_review_status"),
        CheckConstraint("internal_consistency IN ('consistent', 'inconsistent', 'unknown')", name="ck_darkweb_claims_consistency"),
        CheckConstraint("recency_assessment IN ('current', 'possibly_recycled', 'old', 'unknown')", name="ck_darkweb_claims_recency"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    claim_summary: Mapped[str] = mapped_column(String(700), nullable=False)
    source_name: Mapped[str] = mapped_column(String(180), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(4096), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    provenance_notes: Mapped[str] = mapped_column(String(1200), nullable=False)
    source_quality: Mapped[str] = mapped_column(String(32), nullable=False)
    independent_corroboration_count: Mapped[int] = mapped_column(nullable=False, default=0)
    corroboration_references: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    internal_consistency: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    recency_assessment: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    proposed_outcome: Mapped[str] = mapped_column(String(40), nullable=False, default="inconclusive")
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    review_note: Mapped[str | None] = mapped_column(String(1200), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    independent_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    independent_label_source: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    independent_labeled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("apt_users.id"), nullable=True)
    evaluation_split: Mapped[str | None] = mapped_column(String(16), nullable=True)
    case_family: Mapped[str | None] = mapped_column(String(240), nullable=True, index=True)
