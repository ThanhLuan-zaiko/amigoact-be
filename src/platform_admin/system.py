"""System health and the quick search of the platform center."""

import platform
import time
from datetime import UTC, datetime, timedelta
from importlib import metadata

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from src.config import get_auth_settings
from src.models.auth import AuthSession, User
from src.models.organizations import Organization
from src.platform_admin.queries import _escape_like
from src.platform_admin.system_schemas import (
    SearchOrganization,
    SearchResult,
    SearchUser,
    SystemHealth,
)
from src.realtime.hub import hub

STARTED_AT = datetime.now(UTC)
SEARCH_LIMIT = 6


def app_version() -> str:
    try:
        return metadata.version("amigoact-be")
    except metadata.PackageNotFoundError:
        return "unknown"


def health(db: Session) -> SystemHealth:
    started = time.perf_counter()
    db.execute(text("SELECT 1"))
    latency = (time.perf_counter() - started) * 1000
    database_size = db.scalar(text("SELECT pg_database_size(current_database())"))
    server_version = db.scalar(text("SHOW server_version"))
    now = datetime.now(UTC)
    sessions = (
        db.scalar(
            select(func.count())
            .select_from(AuthSession)
            .where(
                AuthSession.revoked_at.is_(None),
                AuthSession.last_seen_at >= now - timedelta(hours=24),
            )
        )
        or 0
    )
    sockets, people, topics = hub.counts()
    return SystemHealth(
        database_ok=True,
        database_latency_ms=round(latency, 2),
        database_size_bytes=int(database_size or 0),
        database_version=str(server_version or ""),
        sessions_last_24h=sessions,
        realtime_sockets=sockets,
        realtime_people=people,
        realtime_topics=topics,
        smtp_configured=bool(get_auth_settings().smtp_host),
        app_version=app_version(),
        python_version=platform.python_version(),
        started_at=STARTED_AT,
        server_time=now,
    )


def search(db: Session, query: str, *, include_users: bool) -> SearchResult:
    like = f"%{_escape_like(query)}%"
    orgs = db.scalars(
        select(Organization)
        .where(
            or_(
                Organization.name.ilike(like, escape="\\"),
                Organization.slug.ilike(like, escape="\\"),
            )
        )
        .order_by(Organization.deleted_at.is_not(None), func.lower(Organization.name))
        .limit(SEARCH_LIMIT)
    ).all()
    users: list[User] = []
    if include_users:
        users = list(
            db.scalars(
                select(User)
                .where(
                    or_(
                        User.full_name.ilike(like, escape="\\"),
                        User.email.ilike(like, escape="\\"),
                    )
                )
                .order_by(func.lower(User.full_name))
                .limit(SEARCH_LIMIT)
            ).all()
        )
    return SearchResult(
        organizations=[
            SearchOrganization(
                id=org.id,
                name=org.name,
                slug=org.slug,
                state="deleted" if org.deleted_at else org.status,
                legal_status=org.legal_status,
            )
            for org in orgs
        ],
        users=[
            SearchUser(
                id=user.id,
                full_name=user.full_name,
                email=user.email,
                status=user.status,
            )
            for user in users
        ],
    )
