"""Encrypting chat text with AES-256-GCM.

New text is sealed with CHAT_ENCRYPTION_KEY. Text sealed with an earlier key still opens while
that key is listed in CHAT_ENCRYPTION_OLD_KEYS; scripts/reseal_chat.py moves it to the current key.
"""

import base64
import binascii
import logging
import os
import uuid
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.config import get_chat_settings

PREFIX = "v1gcm:"
NONCE_BYTES = 12

logger = logging.getLogger(__name__)


class CipherError(Exception):
    """Stored text that is not a sealed token at all: plain text or broken base64."""


class KeyMissing(CipherError):
    """A well-formed token that no configured key opens.

    It was written under a key that is no longer configured, or it was changed or moved to
    another row. The row is kept as it is, so it opens again once its key is listed.
    """


@lru_cache
def _cipher(key: str) -> AESGCM:
    return AESGCM(base64.b64decode(key))


def _keys() -> list[str]:
    settings = get_chat_settings()
    return [settings.chat_encryption_key, *settings.old_keys]


def seal(text: str, bound_to: uuid.UUID) -> str:
    """The row's ID is authenticated, so a ciphertext copied to another row will not open."""
    nonce = os.urandom(NONCE_BYTES)
    cipher = _cipher(get_chat_settings().chat_encryption_key)
    sealed = cipher.encrypt(nonce, text.encode("utf-8"), bound_to.bytes)
    return PREFIX + base64.b64encode(nonce + sealed).decode("ascii")


def open_with_index(token: str, bound_to: uuid.UUID) -> tuple[str, int]:
    """The text, and which key opened it: 0 is the current key, 1 and up are old keys."""
    if not token.startswith(PREFIX):
        raise CipherError("missing version prefix")
    try:
        raw = base64.b64decode(token[len(PREFIX) :], validate=True)
    except binascii.Error as exc:
        raise CipherError("not base64") from exc
    for index, key in enumerate(_keys()):
        try:
            plain = _cipher(key).decrypt(
                raw[:NONCE_BYTES], raw[NONCE_BYTES:], bound_to.bytes
            )
        except InvalidTag:
            continue
        return plain.decode("utf-8"), index
    raise KeyMissing("authentication failed")


def open_text(token: str, bound_to: uuid.UUID) -> str:
    return open_with_index(token, bound_to)[0]


def open_or_none(token: str, bound_to: uuid.UUID) -> str | None:
    """None when no configured key opens the token; plain or broken rows still raise."""
    try:
        return open_text(token, bound_to)
    except KeyMissing:
        logger.warning("chat text %s does not open with any configured key", bound_to)
        return None
