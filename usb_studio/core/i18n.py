"""Extensible JSON-based internationalization (i18n) helper.

To add a new language, simply place a `<lang_code>.json` file inside
`usb_studio/locales/` containing `"_meta": {"code": "...", "name": "..."}`
and any subset of translation keys (missing keys fall back to `zh_CN`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

DEFAULT_LANG = "zh_CN"
_current_lang = DEFAULT_LANG
_cache: dict[str, dict] = {}


def get_locales_dir() -> Path:
    """Resolve locales directory both in source checkouts and PyInstaller bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "usb_studio" / "locales"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parent.parent / "locales"


def available_languages() -> list[tuple[str, str]]:
    """Return sorted list of `(code, display_name)` from `usb_studio/locales/*.json`."""
    loc_dir = get_locales_dir()
    found: list[tuple[str, str]] = []
    if loc_dir.is_dir():
        for path in sorted(loc_dir.glob("*.json")):
            data = _load_locale(path.stem)
            meta = data.get("_meta") or {}
            code = str(meta.get("code") or path.stem)
            name = str(meta.get("name") or code)
            found.append((code, name))
    if not found:
        return [("zh_CN", "简体中文")]
    # Keep zh_CN and en_US at top if present
    order = {"zh_CN": 0, "en_US": 1}
    found.sort(key=lambda item: (order.get(item[0], 99), item[0]))
    return found


def _load_locale(code: str) -> dict:
    if code in _cache:
        return _cache[code]
    path = get_locales_dir() / f"{code}.json"
    if not path.is_file():
        _cache[code] = {}
        return _cache[code]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        _cache[code] = data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        _cache[code] = {}
    return _cache[code]


def set_language(code: str) -> str:
    global _current_lang
    avail = {c for c, _ in available_languages()}
    _current_lang = code if code in avail else DEFAULT_LANG
    return _current_lang


def get_language() -> str:
    return _current_lang


def t(key: str, **kwargs) -> str:
    """Translate a key in the active locale with automatic fallback to zh_CN."""
    active = _load_locale(_current_lang)
    text = active.get(key)
    if text is None:
        fallback = _load_locale(DEFAULT_LANG)
        text = fallback.get(key, key)
    if kwargs:
        try:
            return str(text).format(**kwargs)
        except Exception:
            return str(text)
    return str(text)
