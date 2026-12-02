"""Bodies of the system health and quick search routes."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class SystemHealth(BaseModel):
    database_ok: bool
    database_latency_ms: float
    database_size_bytes: int
    database_version: str
    sessions_last_24h: int
    realtime_sockets: int
    realtime_people: int
    realtime_topics: int
    smtp_configured: bool
    app_version: str
    python_version: str
    started_at: datetime
    server_time: datetime


class SearchOrganization(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    state: str
    legal_status: str


class SearchUser(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    status: str


class SearchResult(BaseModel):
    organizations: list[SearchOrganization]
    users: list[SearchUser]
