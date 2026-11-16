"""Pictures from public posts, shown on activity and organization cards.

Only pictures of posts that anyone may read count: published, public, not hidden,
not deleted, in a live organization (the same rule as the feed for a visitor).
Videos are left out, because a card shows a still picture.
"""

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.media import service as media_service
from src.media.focus import CardPicture, focus_of
from src.models.media import MediaAsset
from src.models.organizations import Organization
from src.models.posts import PostMedia
from src.posts.visibility import published_posts

# How many post pictures an organization card shows.
ORG_PICTURE_COUNT = 4


def _url(asset_id: uuid.UUID) -> str:
    return f"/media/{asset_id}/file"


def _card(asset: MediaAsset) -> CardPicture:
    return CardPicture(url=_url(asset.asset_id), focus=focus_of(asset))


def _newest_pictures(
    db: Session, key: str, keys: set[uuid.UUID], per_key: int
) -> dict[uuid.UUID, list[CardPicture]]:
    """The pictures of the newest public posts for each key, newest post first.

    key names the post column to group by: "org_id" or "activity_id".
    """
    if not keys:
        return {}
    posts = published_posts(None).subquery()
    column: Any = posts.c[key]
    rank = (
        func.row_number()
        .over(
            partition_by=column,
            order_by=(
                posts.c.published_at.desc().nulls_last(),
                posts.c.post_id.desc(),
                PostMedia.position,
                PostMedia.asset_id,
            ),
        )
        .label("rank")
    )
    ranked = (
        select(column.label("key"), PostMedia.asset_id.label("asset_id"), rank)
        .select_from(posts)
        .join(PostMedia, PostMedia.post_id == posts.c.post_id)
        .join(MediaAsset, MediaAsset.asset_id == PostMedia.asset_id)
        .where(
            column.in_(keys),
            MediaAsset.mime.like("image/%"),
            MediaAsset.deleted_at.is_(None),
            MediaAsset.upload_status == media_service.ACTIVE,
        )
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.key, MediaAsset)
        .join(MediaAsset, MediaAsset.asset_id == ranked.c.asset_id)
        .where(ranked.c.rank <= per_key)
        .order_by(ranked.c.key, ranked.c.rank)
    )
    found: dict[uuid.UUID, list[CardPicture]] = defaultdict(list)
    for owner, asset in rows:
        found[owner].append(_card(asset))
    return dict(found)


def org_post_pictures(
    db: Session, org_ids: set[uuid.UUID]
) -> dict[uuid.UUID, list[CardPicture]]:
    """Up to ORG_PICTURE_COUNT pictures from each organization's newest public posts."""
    return _newest_pictures(db, "org_id", org_ids, ORG_PICTURE_COUNT)


def activity_pictures(
    db: Session, activities: dict[uuid.UUID, str]
) -> dict[uuid.UUID, CardPicture]:
    """One picture per activity, keyed by activity id.

    activities maps each activity id to its organization slug. The first picture of
    the newest public post about the activity wins; without one, the cover of the
    organization stands in. Activities with neither are left out.
    """
    from_posts = _newest_pictures(db, "activity_id", set(activities), 1)
    missing = {slug for key, slug in activities.items() if key not in from_posts}
    covers: dict[str, CardPicture] = {}
    if missing:
        for slug, asset in db.execute(
            select(Organization.slug, MediaAsset)
            .join(MediaAsset, MediaAsset.asset_id == Organization.cover_media_id)
            .where(Organization.slug.in_(missing))
        ):
            covers[slug] = _card(asset)
    pictures: dict[uuid.UUID, CardPicture] = {}
    for key, slug in activities.items():
        if key in from_posts:
            pictures[key] = from_posts[key][0]
        elif slug in covers:
            pictures[key] = covers[slug]
    return pictures
