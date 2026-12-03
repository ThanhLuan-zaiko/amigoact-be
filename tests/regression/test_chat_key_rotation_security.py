"""A changed CHAT_ENCRYPTION_KEY once made GET /chat/inbox fail with 500 (CipherError).

Messages no configured key opens must keep their stored text, stay out of view, and never be
overwritten by an edit or quoted by a reply, so they read again once their key is found.
"""

import uuid

import pytest

from src.models.chat import OrgRoomMessage
from tests.activity_helpers import Bearer, user
from tests.chat_helpers import send, sent
from tests.chat_key_helpers import new_key, use_keys
from tests.conftest import ApiContext
from tests.media_helpers import db_row
from tests.post_helpers import open_org


def _room_with_a_lost_message(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch, name: str
) -> tuple[dict[str, str], str, dict]:
    owner, _ = user(api, bearer, name)
    slug = open_org(api, owner)
    room: str = api.client.get(f"/organizations/{slug}", headers=owner).json()["id"]
    use_keys(monkeypatch, new_key())
    message = sent(api, owner, room, "Viet bang khoa cu")
    use_keys(monkeypatch, new_key())
    return owner, room, message


def test_inbox_still_loads_after_the_key_changed(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, room, _ = _room_with_a_lost_message(api, bearer, monkeypatch, "inbox500")

    response = api.client.get("/chat/inbox", headers=owner)

    assert response.status_code == 200
    assert room in {item["room_id"] for item in response.json()["items"]}


def test_an_unreadable_message_cannot_be_edited_over(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _, message = _room_with_a_lost_message(api, bearer, monkeypatch, "noedit")
    stored = db_row(OrgRoomMessage, uuid.UUID(message["id"])).body

    response = api.client.patch(
        f"/messages/{message['id']}", headers=owner, json={"body": "Ghi de"}
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "message_unreadable"
    assert db_row(OrgRoomMessage, uuid.UUID(message["id"])).body == stored


def test_an_unreadable_message_cannot_be_quoted(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, room, message = _room_with_a_lost_message(
        api, bearer, monkeypatch, "noquote"
    )

    response = send(api, owner, room, "Tra loi", reply_to_id=message["id"])

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "message_unreadable"
