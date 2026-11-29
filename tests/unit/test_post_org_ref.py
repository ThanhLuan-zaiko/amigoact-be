import uuid

from src.posts.schemas import OrgRef


def test_logo_url_defaults_to_none() -> None:
    ref = OrgRef(slug="clb-test", name="CLB Test")

    assert ref.logo_url is None
    assert ref.model_dump()["logo_url"] is None


def test_logo_url_passes_through() -> None:
    media_id = uuid.uuid7()

    ref = OrgRef(slug="clb-test", name="CLB Test", logo_url=f"/media/{media_id}/file")

    assert ref.logo_url == f"/media/{media_id}/file"
