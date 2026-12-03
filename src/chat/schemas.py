"""Request and response bodies of the chat API."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)
from pydantic_core import PydanticCustomError

from src.chat.rules import (
    ATTACHMENT_LIMIT,
    CHANNEL_NAME_MAX,
    CHANNEL_TOPIC_MAX,
    EMOJI_MAX,
    MESSAGE_LIMIT,
)
from src.organizations.role_schemas import MemberRoleBadge
from src.organizations.schemas import StrictRequest
from src.validation import Uuid7, multi_line, single_line

ChannelName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=CHANNEL_NAME_MAX),
    AfterValidator(single_line),
]
ChannelTopic = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=CHANNEL_TOPIC_MAX
    ),
    AfterValidator(single_line),
]
# May be empty when the message carries pictures or videos. The rule lives on the request.
MessageText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=MESSAGE_LIMIT),
    AfterValidator(multi_line),
]
Emoji = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=EMOJI_MAX),
    AfterValidator(single_line),
]


class ChannelCreate(StrictRequest):
    name: ChannelName
    topic: ChannelTopic | None = None
    visibility: Literal["open", "restricted"] = "open"
    member_ids: list[Uuid7] = Field(default_factory=list, max_length=100)


class MembersAdd(StrictRequest):
    user_ids: list[Uuid7] = Field(min_length=1, max_length=100)


class DmOpen(StrictRequest):
    user_id: Uuid7


def _empty_message() -> PydanticCustomError:
    return PydanticCustomError("string_too_short", "message needs text or a file")


class MessageSend(StrictRequest):
    body: MessageText = ""
    reply_to_id: Uuid7 | None = None
    # Uploaded with POST /media first. The order here is the order in the album.
    attachment_ids: list[Uuid7] = Field(
        default_factory=list, max_length=ATTACHMENT_LIMIT
    )

    @model_validator(mode="after")
    def _needs_text_or_files(self) -> MessageSend:
        if not self.body and not self.attachment_ids:
            raise _empty_message()
        if len(set(self.attachment_ids)) != len(self.attachment_ids):
            raise PydanticCustomError("attachment_duplicate", "file sent twice")
        return self


class MessageEdit(StrictRequest):
    # Empty only for a message with files; the service checks that against the database.
    body: MessageText


class ReactionAdd(StrictRequest):
    emoji: Emoji


class ReadMark(StrictRequest):
    message_id: Uuid7


class ChannelResponse(BaseModel):
    id: uuid.UUID
    name: str
    topic: str | None
    visibility: str
    archived: bool
    created_at: datetime


class ChannelList(BaseModel):
    items: list[ChannelResponse]


class DmResponse(BaseModel):
    room_id: uuid.UUID
    peer_id: uuid.UUID
    peer_name: str


class DmList(BaseModel):
    items: list[DmResponse]


class ReactionCount(BaseModel):
    emoji: str
    count: int
    mine: bool


class ReplyPreview(BaseModel):
    id: uuid.UUID
    author_name: str
    body: str
    # True when no configured key opens the quoted text; body is then empty.
    unreadable: bool = False


class AttachmentResponse(BaseModel):
    id: uuid.UUID
    # Relative to the API, like MediaResponse. Only people in the room can read it.
    url: str
    kind: str
    mime: str
    size_bytes: int
    name: str | None


class MessageResponse(BaseModel):
    id: uuid.UUID
    room_id: uuid.UUID
    author_id: uuid.UUID
    author_name: str
    # The author's place in the organization: owner flag, and their highest role.
    # The role is null for the owner and for members without a role.
    author_is_owner: bool
    author_role: MemberRoleBadge | None
    body: str
    # True when no configured key opens the stored text; body is then empty.
    # The row is kept, and it reads again once its key is in CHAT_ENCRYPTION_OLD_KEYS.
    unreadable: bool = False
    attachments: list[AttachmentResponse]
    reply_to: ReplyPreview | None
    reactions: list[ReactionCount]
    pinned: bool
    edited_at: datetime | None
    created_at: datetime


class MessagePage(BaseModel):
    items: list[MessageResponse]
    next_before: uuid.UUID | None


class UnreadItem(BaseModel):
    room_id: uuid.UUID
    count: int


class UnreadList(BaseModel):
    items: list[UnreadItem]


class TicketResponse(BaseModel):
    ticket: str
    expires_at: datetime


class MessageList(BaseModel):
    items: list[MessageResponse]


class ChannelMember(BaseModel):
    user_id: uuid.UUID
    full_name: str
    avatar_url: str | None
    added_at: datetime


class ChannelMemberList(BaseModel):
    items: list[ChannelMember]
