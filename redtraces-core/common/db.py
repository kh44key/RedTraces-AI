"""Async SQLAlchemy database configuration."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from common.models import Base


load_dotenv()
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://redtraces:redtraces@localhost:5432/redtracesai",
)

engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
AsyncSessionFactory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db() -> None:
    """Create tables and apply the small pre-Alembic schema compatibility fix."""
    async with engine.begin() as connection:
        # Multiple Compose services may initialize concurrently. The transaction
        # advisory lock serializes this temporary create_all-based migration.
        await connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('redtracesai:init_db'))")
        )
        await connection.run_sync(Base.metadata.create_all)
        await connection.execute(
            text(
                "ALTER TABLE darkweb_claims ADD COLUMN IF NOT EXISTS "
                "independent_labeled_by UUID REFERENCES apt_users(id)"
            )
        )
        await connection.execute(
            text(
                "ALTER TABLE darkweb_claims ADD COLUMN IF NOT EXISTS "
                "corroboration_references JSONB NOT NULL DEFAULT '[]'::jsonb"
            )
        )
        # `create_all` creates new tables but does not add columns to an
        # existing apt_users table. Keep this additive compatibility migration
        # idempotent until a versioned Alembic migration is introduced.
        await connection.execute(text("ALTER TABLE apt_users ADD COLUMN IF NOT EXISTS email VARCHAR(320)"))
        await connection.execute(text("ALTER TABLE apt_users ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT FALSE"))
        await connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_apt_users_email_lower ON apt_users (lower(email)) WHERE email IS NOT NULL"))
        constraint_definition = await connection.scalar(
            text(
                """
                SELECT pg_get_constraintdef(oid)
                FROM pg_constraint
                WHERE conname = 'ck_collected_messages_platform'
                  AND conrelid = 'collected_messages'::regclass
                """
            )
        )
        required_platforms = ("discord", "autodiscovery", "x", "facebook", "instagram")
        if constraint_definition and any(
            f"'{platform}'" not in constraint_definition for platform in required_platforms
        ):
            await connection.execute(
                text(
                    "ALTER TABLE collected_messages "
                    "DROP CONSTRAINT ck_collected_messages_platform"
                )
            )
            await connection.execute(
                text(
                    """
                    ALTER TABLE collected_messages
                    ADD CONSTRAINT ck_collected_messages_platform
                    CHECK (
                        platform IN (
                            'telegram',
                            'discord',
                            'reddit',
                            'darkweb',
                            'autodiscovery',
                            'x',
                            'facebook',
                            'instagram'
                        )
                    )
                    """
                )
            )
