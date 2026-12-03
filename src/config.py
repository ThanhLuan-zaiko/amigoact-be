"""Application settings read only from the .env file."""

import base64
import binascii
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


class DotenvSettings(BaseSettings):
    """Base class. Values come only from `.env`, never from code or OS variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (dotenv_settings,)


class Settings(DotenvSettings):
    """Runtime settings needed to reach the database."""

    database_url: str


class AuthSettings(DotenvSettings):
    """Settings for tokens and account emails."""

    jwt_secret: str = Field(min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    password_reset_minutes: int = 60
    email_verification_hours: int = 24
    frontend_url: str = "http://localhost:3000"
    # Without an SMTP host, emails are written to the application log.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@amigoact.local"


class MediaSettings(DotenvSettings):
    """Where uploaded files are kept on the local disk."""

    # Relative paths are resolved from the directory the server starts in.
    media_dir: Path = Path("media")
    # Video transcoding (docs/media.md). The worker runs inside the API process when
    # video_worker is true, or alone with scripts/media_worker.py.
    video_worker: bool = False
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    video_timeout_seconds: int = 900


@lru_cache
def get_media_settings() -> MediaSettings:
    return MediaSettings()


class PlatformSettings(DotenvSettings):
    """Platform administration bootstrap and one-time account provisioning."""

    platform_admin_emails: str = ""
    # Used only by scripts/create_platform_admin.py. Remove it after provisioning.
    platform_admin_password: str = ""
    platform_admin_full_name: str = "Platform Admin"


def _check_chat_key(name: str, value: str) -> None:
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"{name} must be base64") from exc
    if len(raw) != 32:
        raise ValueError(f"{name} must decode to 32 bytes")


class ChatSettings(DotenvSettings):
    """Keys that encrypt chat messages. Losing a key makes its messages unreadable."""

    # Base64 of 32 random bytes, for example from: openssl rand -base64 32
    chat_encryption_key: str
    # Earlier keys, comma separated. They only open old messages; new text uses the key above.
    # scripts/reseal_chat.py moves old messages to the current key so these can be removed.
    chat_encryption_old_keys: str = ""

    @field_validator("chat_encryption_key")
    @classmethod
    def _must_be_a_256_bit_key(cls, value: str) -> str:
        _check_chat_key("CHAT_ENCRYPTION_KEY", value)
        return value

    @field_validator("chat_encryption_old_keys")
    @classmethod
    def _each_old_key_is_256_bit(cls, value: str) -> str:
        for key in _split_keys(value):
            _check_chat_key("CHAT_ENCRYPTION_OLD_KEYS", key)
        return value

    @property
    def old_keys(self) -> list[str]:
        return _split_keys(self.chat_encryption_old_keys)


def _split_keys(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


@lru_cache
def get_platform_settings() -> PlatformSettings:
    return PlatformSettings()


@lru_cache
def get_chat_settings() -> ChatSettings:
    return ChatSettings()


def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_auth_settings() -> AuthSettings:
    return AuthSettings()
