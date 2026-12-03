import base64
import os
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.chat.crypto import (
    CipherError,
    KeyMissing,
    open_or_none,
    open_text,
    open_with_index,
    seal,
)
from src.chat.reseal import reseal_rows
from src.config import ChatSettings
from src.models.chat import OrgRoomMessage
from tests.chat_key_helpers import new_key, use_keys


def test_text_from_an_old_key_opens_while_that_key_is_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = uuid.uuid7()
    old, current = new_key(), new_key()
    use_keys(monkeypatch, old)
    token = seal("tin cu", row)

    use_keys(monkeypatch, current, old)

    assert open_with_index(token, row) == ("tin cu", 1)


def test_new_text_is_always_sealed_with_the_current_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = uuid.uuid7()
    old, current = new_key(), new_key()
    use_keys(monkeypatch, current, old)

    token = seal("tin moi", row)

    assert open_with_index(token, row) == ("tin moi", 0)
    use_keys(monkeypatch, current)
    assert open_text(token, row) == "tin moi"


def test_text_no_key_opens_is_key_missing_not_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = uuid.uuid7()
    use_keys(monkeypatch, new_key())
    token = seal("bi mat", row)
    use_keys(monkeypatch, new_key())

    with pytest.raises(KeyMissing):
        open_text(token, row)
    assert open_or_none(token, row) is None


@pytest.mark.parametrize("token", ["plain text", "v1gcm:not base64!!"])
def test_open_or_none_still_refuses_rows_that_are_not_tokens(token: str) -> None:
    with pytest.raises(CipherError) as caught:
        open_or_none(token, uuid.uuid7())
    assert not isinstance(caught.value, KeyMissing)


def test_settings_split_and_check_old_keys(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    current, first, second = new_key(), new_key(), new_key()

    env_file.write_text(f"CHAT_ENCRYPTION_KEY={current}\n", encoding="utf-8")
    assert ChatSettings(_env_file=env_file).old_keys == []

    env_file.write_text(
        f"CHAT_ENCRYPTION_KEY={current}\nCHAT_ENCRYPTION_OLD_KEYS={first}, {second}\n",
        encoding="utf-8",
    )
    assert ChatSettings(_env_file=env_file).old_keys == [first, second]

    short = base64.b64encode(os.urandom(16)).decode()
    env_file.write_text(
        f"CHAT_ENCRYPTION_KEY={current}\nCHAT_ENCRYPTION_OLD_KEYS={first},{short}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        ChatSettings(_env_file=env_file)


def _row(body: str, message_id: uuid.UUID) -> OrgRoomMessage:
    return OrgRoomMessage(
        message_id=message_id, room_id=uuid.uuid7(), author_id=uuid.uuid7(), body=body
    )


def test_reseal_moves_old_text_and_leaves_the_rest_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old, lost, current = new_key(), new_key(), new_key()
    ids = [uuid.uuid7() for _ in range(4)]
    use_keys(monkeypatch, old)
    from_old = _row(seal("tu khoa cu", ids[0]), ids[0])
    use_keys(monkeypatch, lost)
    from_lost = _row(seal("khoa da mat", ids[1]), ids[1])
    use_keys(monkeypatch, current, old)
    on_current = _row(seal("khoa hien tai", ids[2]), ids[2])
    broken = _row("khong ma hoa", ids[3])
    rows = [from_old, from_lost, on_current, broken]
    before = [row.body for row in rows]

    dry = reseal_rows(rows, apply=False)
    assert [row.body for row in rows] == before
    assert (dry.current, dry.resealed) == (1, 1)

    report = reseal_rows(rows, apply=True)

    assert (report.current, report.resealed) == (1, 1)
    assert report.unreadable == [ids[1]]
    assert report.broken == [ids[3]]
    assert from_old.body != before[0]
    assert [from_lost.body, on_current.body, broken.body] == before[1:]
    use_keys(monkeypatch, current)
    assert open_text(from_old.body, ids[0]) == "tu khoa cu"


def test_reseal_also_moves_the_quoted_reply_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old, current = new_key(), new_key()
    parent_id, reply_id = uuid.uuid7(), uuid.uuid7()
    use_keys(monkeypatch, old)
    reply = _row(seal("tra loi", reply_id), reply_id)
    reply.reply_to_id = parent_id
    reply.reply_to_body = seal("trich dan", parent_id)

    use_keys(monkeypatch, current, old)
    report = reseal_rows([reply], apply=True)

    assert report.resealed == 2
    use_keys(monkeypatch, current)
    assert open_text(reply.reply_to_body, parent_id) == "trich dan"
