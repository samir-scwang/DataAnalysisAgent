from __future__ import annotations

import re


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,32}$")


def normalize_username(value: str) -> str:
    return value.strip().lower()


def normalize_email(value: str) -> str:
    return value.strip().lower()


def is_valid_username(value: str) -> bool:
    return bool(USERNAME_PATTERN.fullmatch(value.strip()))


def resolve_login_kind(login: str) -> str:
    return "email" if "@" in login else "username"
