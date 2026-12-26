import hashlib
import hmac
import json
import time

from dataclasses import dataclass
from urllib.parse import parse_qsl


MAX_AUTH_AGE = 3600


class TelegramAuthError(Exception):
    pass


@dataclass(frozen=True)
class TelegramUser:
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None


def validate_init_data(
    init_data: str,
    bot_token: str,
) -> TelegramUser:

    if not init_data or len(init_data) > 16384:
        raise TelegramAuthError("Invalid initData")

    if not bot_token:
        raise RuntimeError("Bot token is not configured")

    try:
        pairs = parse_qsl(
            init_data,
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=64,
        )
    except ValueError:
        raise TelegramAuthError("Invalid initData")

    data = dict(pairs)

    if len(data) != len(pairs):
        raise TelegramAuthError("Duplicate fields")

    received_hash = data.pop("hash", None)

    if not received_hash:
        raise TelegramAuthError("Missing hash")

    data_check_string = "\n".join(
        f"{key}={value}"
        for key, value in sorted(data.items())
    )

    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode(),
        hashlib.sha256,
    ).digest()

    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode(),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(
        calculated_hash,
        received_hash,
    ):
        raise TelegramAuthError("Invalid signature")

    try:
        auth_date = int(data["auth_date"])
    except (KeyError, ValueError):
        raise TelegramAuthError("Invalid auth date")

    now = int(time.time())

    if auth_date > now + 30:
        raise TelegramAuthError("Invalid auth date")

    if now - auth_date > MAX_AUTH_AGE:
        raise TelegramAuthError("Authorization expired")

    try:
        user = json.loads(data["user"])

        if type(user["id"]) is not int or user["id"] <= 0:
            raise ValueError("Invalid user ID")

        return TelegramUser(
            id=user["id"],
            first_name=user["first_name"],
            last_name=user.get("last_name"),
            username=user.get("username"),
            photo_url=user.get("photo_url"),
        )

    except (KeyError, ValueError, TypeError, AttributeError):
        raise TelegramAuthError("Invalid user data")

import os

from fastapi import Header, HTTPException


async def get_current_user(
    authorization: str | None = Header(default=None),
) -> TelegramUser:

    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Authorization required",
        )

    scheme, _, init_data = authorization.partition(" ")

    if scheme.lower() != "tma" or not init_data:
        raise HTTPException(
            status_code=401,
            detail="Invalid authorization format",
        )

    bot_token = os.getenv("BOT_TOKEN")

    if not bot_token:
        raise HTTPException(
            status_code=503,
            detail="Authorization unavailable",
        )

    try:
        return validate_init_data(
            init_data,
            bot_token,
        )

    except TelegramAuthError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authorization",
        )