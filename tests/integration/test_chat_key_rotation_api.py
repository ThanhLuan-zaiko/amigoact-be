import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.app import app
from src.chat.reseal import reseal_rows
from src.models.chat import OrgRoomMessage
from tests.activity_helpers import Bearer, user
from tests.chat_helpers import messages, sent
from tests.chat_key_helpers import new_key, use_keys
from tests.conftest import ApiContext
from tests.media_helpers import db_row
from tests.post_helpers import open_org


def _general_room(api: ApiContext, headers: dict[str, str], slug: str) -> str:
    room_id: str = api.client.get(f"/organizations/{slug}", headers=headers).json()[
        "id"
    ]
    return room_id


def _inbox_room(api: ApiContext, headers: dict[str, str], room: str) -> dict:
    response = api.client.get("/chat/inbox", headers=headers)
    assert response.status_code == 200, response.text
    found: dict = next(i for i in response.json()["items"] if i["room_id"] == room)
    return found


def test_messages_from_a_missing_key_are_marked_unreadable_and_kept(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _ = user(api, bearer, "lostkey")
    slug = open_org(api, owner)
    room = _general_room(api, owner, slug)
    old = new_key()
    use_keys(monkeypatch, old)
    message = sent(api, owner, room, "Truoc khi doi khoa")
    stored = db_row(OrgRoomMessage, uuid.UUID(message["id"])).body

    use_keys(monkeypatch, new_key())

    item = messages(api, owner, room)[0]
    assert (item["body"], item["unreadable"]) == ("", True)
    last = _inbox_room(api, owner, room)["last_message"]
    assert (last["preview"], last["unreadable"]) == ("", True)
    assert db_row(OrgRoomMessage, uuid.UUID(message["id"])).body == stored


def test_listing_the_old_key_reads_the_messages_again(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _ = user(api, bearer, "oldkey")
    slug = open_org(api, owner)
    room = _general_room(api, owner, slug)
    old, current = new_key(), new_key()
    use_keys(monkeypatch, old)
    parent = sent(api, owner, room, "Tin goc")
    sent(api, owner, room, "Tra loi", reply_to_id=parent["id"])

    use_keys(monkeypatch, current, old)

    reply, first = messages(api, owner, room)[:2]
    assert (first["body"], first["unreadable"]) == ("Tin goc", False)
    assert reply["reply_to"] == {
        "id": parent["id"],
        "author_name": reply["author_name"],
        "body": "Tin goc",
        "unreadable": False,
    }
    assert _inbox_room(api, owner, room)["last_message"]["preview"] == "Tra loi"


def test_reseal_moves_messages_so_the_old_key_can_be_dropped(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _ = user(api, bearer, "resealer")
    slug = open_org(api, owner)
    room = _general_room(api, owner, slug)
    old, current = new_key(), new_key()
    use_keys(monkeypatch, old)
    message = sent(api, owner, room, "Chuyen sang khoa moi")
    use_keys(monkeypatch, current, old)

    with Session(app.state.engine) as db:
        rows = db.scalars(
            select(OrgRoomMessage)
            .where(OrgRoomMessage.message_id == uuid.UUID(message["id"]))
            .with_for_update()
        ).all()
        report = reseal_rows(rows, apply=True)
        db.commit()

    assert report.resealed == 1
    use_keys(monkeypatch, current)
    assert messages(api, owner, room)[0]["body"] == "Chuyen sang khoa moi"
