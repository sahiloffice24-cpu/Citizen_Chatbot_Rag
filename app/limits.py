"""Limits per person: questions that go to the AI, and photos.

Questions answered from our own data cost nothing and are NOT limited (decided 2026-12-16). The message
limits (RATE_LIMIT_PER_MINUTE, _PER_DAY, _IP_PER_MINUTE) are off unless set in .env, e.g. during an attack.

Who is "one person": the random id the chat page keeps on the phone (X-Device-Id header). Without
one, the internet address (IP) is used. Many phones in India share one IP, so an IP alone would block
neighbours; but an id can be faked, so every IP also has its own, much higher limit.

Over a limit the citizen gets a normal chat reply saying how long to wait (app/main.py), and the
registration or quiz they were in stays open. A refused message is not counted, so waiting always helps.

Counts are in the memory of one server process and start again with it. With several workers or
servers each one counts by itself: also set a limit on the proxy (README, "Limit requests per person").
"""
import contextvars
import hashlib
import ipaddress
import math
import os
import re
import time
from collections import OrderedDict, deque

from . import i18n

DEVICE_ID = re.compile(r"[A-Za-z0-9-]{16,64}")
MAX_KEYS = 200_000  # people remembered at once; the ones not seen for longest are forgotten first
MINUTE, HOUR, DAY = 60, 3600, 86400

_times: "OrderedDict[str, deque[float]]" = OrderedDict()        # short windows: the time of each message
_days: "OrderedDict[str, tuple[int, int]]" = OrderedDict()      # day limits: (day, count)
_person: contextvars.ContextVar[str] = contextvars.ContextVar("limits_person", default="")


def _limit(name: str, default: int) -> int:
    """A limit from .env; 0 = no limit."""
    try:
        return max(0, int(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


def _trim(store: OrderedDict) -> None:
    while len(store) > MAX_KEYS:
        store.popitem(last=False)


def _wait(key: str, limit: int, window: int, now: float) -> int:
    """Seconds until `key` may send again; 0 = now."""
    times = _times.get(key)
    if not limit or not times:
        return 0
    while times and times[0] <= now - window:
        times.popleft()
    return max(1, math.ceil(times[0] + window - now)) if len(times) >= limit else 0


def _count(key: str, limit: int, now: float) -> None:
    if limit:
        _times.setdefault(key, deque()).append(now)
        _times.move_to_end(key)
        _trim(_times)


def _today(now: float) -> int:
    return int((now + 5.5 * HOUR) // DAY)  # a new day starts at midnight in India


def _used_today(key: str, now: float) -> int:
    day, count = _days.get(key, (0, 0))
    return count if day == _today(now) else 0


def _count_day(key: str, now: float) -> None:
    _days[key] = (_today(now), _used_today(key, now) + 1)
    _days.move_to_end(key)
    _trim(_days)


def _network(ip: str | None) -> str:
    """The address to count: one IPv6 connection has billions of addresses, so its /64 network counts as one."""
    try:
        address = ipaddress.ip_address(ip or "")
    except ValueError:
        return ip or "unknown"
    return str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else str(address)


def check(device_id: str | None, ip: str | None, photo: bool = False) -> tuple[str, int] | None:
    """Counts this message, or (which limit, seconds to wait) when it is over one."""
    now = time.time()
    ip = _network(ip)
    known = bool(device_id and DEVICE_ID.fullmatch(device_id))
    person = "d:" + hashlib.sha256(device_id.encode()).hexdigest()[:24] if known else "ip:" + ip
    _person.set(person)

    per_minute = _limit("RATE_LIMIT_PER_MINUTE", 0)
    per_day = _limit("RATE_LIMIT_PER_DAY", 0)
    photos = _limit("RATE_LIMIT_PHOTOS_PER_HOUR", 10) if photo else 0
    ip_minute = _limit("RATE_LIMIT_IP_PER_MINUTE", 0)

    if per_day and _used_today(person, now) >= per_day:
        return "day", int((_today(now) + 1) * DAY - 5.5 * HOUR - now) + 1
    if wait := _wait("photo:" + person, photos, HOUR, now):
        return "photo", wait
    if wait := max(_wait(person, per_minute, MINUTE, now), _wait("all:" + ip, ip_minute, MINUTE, now)):
        return "minute", wait
    _count(person, per_minute, now)
    _count("all:" + ip, ip_minute, now)
    _count("photo:" + person, photos, now)
    if per_day:
        _count_day(person, now)
    return None


def ai_allowed() -> bool:
    """One person cannot use up the day's AI questions (LLM_DAILY_LIMIT) for everybody."""
    person, limit = _person.get(), _limit("LLM_DAILY_LIMIT_PER_PERSON", 10)
    if not person or not limit:
        return True
    key, now = "ai:" + person, time.time()
    if _used_today(key, now) >= limit:
        return False
    _count_day(key, now)
    return True


def reply(which: str, wait: int, lang: str | None, message: str) -> dict:
    """What the citizen reads, in their language. `detail` is the same text for older pages."""
    lang = i18n.choose(lang, message)
    token = i18n.set_lang(lang)
    try:
        if which == "day":
            text = i18n.tr("You have sent a lot of messages today, so I can't answer more for now. Please come back tomorrow.")
        elif which == "photo":
            text = i18n.trf("You have sent many photos. Please wait {minutes} min before sending another one.",
                            minutes=math.ceil(wait / 60))
        else:
            text = i18n.trf("You are sending messages very fast. Please wait {seconds} seconds and try again.", seconds=wait)
    finally:
        i18n.reset(token)
    return {"answer": text, "detail": text, "answer_guide": "rate_limited", "retry_after": wait, "lang": lang}
