"""Shared content with localized display fields; English remains the default route."""
from __future__ import annotations

from decimal import Decimal
import re
from urllib.parse import urlsplit, urlunsplit

PAGE_PATHS = ("/", "/publications/", "/team/", "/news/", "/cv/")


def localized_url(value: str, locale: str) -> str:
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return value
    path = parts.path
    if path.startswith("/zh/"):
        path = path[3:]
    if path not in PAGE_PATHS and path != "/404.html":
        return value
    if locale == "zh":
        path = "/zh" + path
    return urlunsplit(("", "", path, parts.query, parts.fragment))


def localize(value, locale: str):
    """Return a copy. Names/IDs stay canonical for search, anchors and paper matching."""
    if isinstance(value, list):
        return [localize(item, locale) for item in value]
    if not isinstance(value, dict):
        return value
    out = {key: localize(item, locale) for key, item in value.items()}
    if locale == "zh":
        for key, item in value.items():
            if key.endswith("_zh") and key != "name_zh":
                out[key[:-3]] = localize(item, locale)
        if isinstance(out.get("date"), str):
            out["date"] = re.sub(r"\b(?:Present|now)\b", "至今", out["date"], flags=re.I)
        badge = out.get("badge", "")
        amount = re.fullmatch(r"([\d.]+)([kM]?) RMB", badge) if isinstance(badge, str) else None
        if amount:
            value = Decimal(amount[1]) * {"": 1, "k": 1000, "M": 1000000}[amount[2]] / 10000
            out["badge"] = f"{value.normalize():f} 万元"
    return out
