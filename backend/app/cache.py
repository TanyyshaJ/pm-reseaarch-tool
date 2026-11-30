"""Shared industry cache: public research reused across workspaces to cut cost per run.

Only public web data goes in here (industry maps, public competitor profiles). Product
data and anything a user typed about their own company never does.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db import session_scope
from app.models import IndustryCache


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def cache_get(key: str) -> Any | None:
    with session_scope() as session:
        row = session.get(IndustryCache, key)
        if row is None or _aware(row.expires_at) < datetime.now(timezone.utc):
            return None
        row.hits += 1
        return row.payload


def cache_put(key: str, kind: str, payload: Any, ttl_days: int) -> None:
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        row = session.get(IndustryCache, key)
        if row is None:
            row = IndustryCache(key=key, kind=kind, payload=payload, expires_at=now)
            session.add(row)
        row.payload = payload
        row.kind = kind
        row.created_at = now
        row.expires_at = now + timedelta(days=ttl_days)
