#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
بوت نقل الأعضاء — نسخة مستضافة تشتغل 24 ساعة.

بياخد الأعضاء الأونلاين من شات (المصدر) ويضيفهم في شات تاني (الهدف)
بحساب تيليجرام بتاع صاحب البوت، من خلال واجهة بوت بأزرار.

التشغيل:
    BOT_TOKEN=123:abc API_ID=123 API_HASH=xxxx python3 mover_bot.py

المتغيرات الاختيارية:
    OWNER_ID        رقم تيليجرام بتاع صاحب البوت (لو مش متحدد، أول واحد يعمل /start يبقى المالك)
    DEV_USERNAME    يوزر المطور لزرار «تواصل مع المطور» (افتراضي Mr_ll7ll)
    UPDATES_URL     لينك قناة التحديثات
    DATA_DIR        مكان قاعدة البيانات (افتراضي ./data)
    PORT            لو المنصة محتاجة بورت، البوت بيفتح فحص صحة بسيط عليه
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import random
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Awaitable, Callable, Optional

from telethon import TelegramClient, errors, functions, utils
from telethon.tl.functions.auth import ReportMissingCodeRequest, ResendCodeRequest
from telethon.sessions import StringSession
from telethon.tl.types import (
    Chat,
    ChatInviteAlready,
    UserStatusLastMonth,
    UserStatusLastWeek,
    UserStatusOffline,
    UserStatusOnline,
    UserStatusRecently,
)

log = logging.getLogger("moverbot")

API_BASE = "https://api.telegram.org/bot{token}/{method}"

# --------------------------------------------------------------------------
# الإعدادات
# --------------------------------------------------------------------------


@dataclass
class Config:
    bot_token: str
    owner_id: Optional[int] = None
    dev_username: str = "Mr_ll7ll"
    updates_url: str = ""
    data_dir: str = "./data"
    api_id: Optional[int] = None
    api_hash: Optional[str] = None
    delay_min: float = 5.0
    delay_max: float = 10.0
    rest_every: int = 25
    rest_seconds: int = 60
    progress_lines: int = 14

    @classmethod
    def from_env(cls) -> "Config":
        def num(name: str, cast=float):
            raw = os.environ.get(name, "").strip()
            return cast(raw) if raw else None

        return cls(
            bot_token=os.environ.get("BOT_TOKEN", "").strip(),
            owner_id=num("OWNER_ID", int),
            dev_username=os.environ.get("DEV_USERNAME", "Mr_ll7ll").strip() or "Mr_ll7ll",
            updates_url=os.environ.get("UPDATES_URL", "").strip(),
            data_dir=os.environ.get("DATA_DIR", "./data").strip() or "./data",
            api_id=num("API_ID", int),
            api_hash=os.environ.get("API_HASH", "").strip() or None,
            delay_min=num("DELAY_MIN") or 5.0,
            delay_max=num("DELAY_MAX") or 10.0,
            rest_every=num("REST_EVERY", int) or 25,
            rest_seconds=num("REST_SECONDS", int) or 60,
        )


# --------------------------------------------------------------------------
# الكلام اللي البوت بيقوله
# --------------------------------------------------------------------------

def screen(title: str, body: str, expandable: bool = False) -> str:
    """كل شاشة: عنوان بولد + المتن جوه بلوك اقتباس."""
    tag = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"<b>{title}</b>\n\n{tag}{body}</blockquote>"


WELCOME_BODY = (
    "1️⃣ «أضف رقم» — تبعت رقمك مرة واحدة، وهو يفضل محفوظ.\n"
    "2️⃣ هيجيلك كود على تيليجرام، ابعتهولي هنا. ولو حسابك فيه تحقق بخطوتين هطلب الباسورد في رسالة لوحدها.\n"
    "3️⃣ «ابدأ النقل» — تبعت لينك الشات اللي هتاخد منه، وبعده لينك الشات اللي هتنقل له.\n"
    "\n"
    "بعد كده أنا بنقل اللي <b>أونلاين دلوقتي بس</b>، وبتخطّى أي حد موجود عندك في الشات التاني أصلاً. "
    "اللي مش أونلاين مش بيتحسب ومش بيتعلم عليه، فلو بقى أونلاين بعدين هجيبه في المرة الجاية.\n"
    "\n"
    "العدّاد بيبدأ من صفر كل مرة تشغّل. مفيش سقف يومي — بفضل أنقل لحد ما تيليجرام يقيد الرقم، "
    "وساعتها بوقف وأسألك تكمل برقم جديد ولا لأ."
)

ASK_PHONE = screen("أضف رقم", "اكتب رقمك بكود دولته:\n<code>+201012345678</code>\n\nوتقدر تبعت كذا رقم مرة واحدة، كل رقم في سطر.")
NUMBER_OK = screen("الكود", "الرقم ده سليم يا معلم، هات الكود اللي وصل لك.")
ASK_PASSWORD = screen("تحقق بخطوتين", "الحساب فيه تحقق بخطوتين. ابعت باسورد التيليجرام هنا.")
ASK_SOURCE = screen("الشات اللي هتاخد منه", "هات لينك الشات (لينك دعوة أو @يوزر).")
ASK_DEST = screen("الشات اللي هتنقل له", "هات لينك الشات (لازم تكون أدمن فيه).")
CONFIRM = screen(
    "تأكيد النقل",
    "من: <b>{src}</b>\nإلى: <b>{dst}</b>\nالحساب: <code>{phone}</code>\n\nاضغط «ابدأ» وأنا أمشي.",
)
NUMBER_RESTRICTED = "<b>الرقم ده متقيد يا معلم</b>"
DENY = screen("مش مسموح", "البوت ده خاص بصاحبه. لو محتاج حاجة زيها كلم المطور.")


def kb(*rows: list[tuple[str, str]]) -> dict:
    return {
        "inline_keyboard": [
            [{"text": t, "callback_data": d, "style": "primary"} for t, d in row]
            for row in rows
        ]
    }


COMMANDS = [
    {"command": "start", "description": "شرح البوت والمنيو"},
    {"command": "addnum", "description": "أضف رقم تيليجرام للنقل"},
    {"command": "run", "description": "ابدأ النقل"},
    {"command": "dev", "description": "تواصل مع المطور"},
    {"command": "channel", "description": "قناة التحديثات"},
]

RETRY_KB = kb([("جرّب رغم كده", "force"), ("رقم تاني", "addnum")])
ASK_PHONE_KB = kb([("تغيير الرقم", "swapnum")])
RESUME_KB = kb([("كمّل النقل", "resume")], [("المنيو", "menu")])


def chat_kb(which: str) -> dict:
    return kb([("تغيير الشات", f"edit:{which}")], [("المنيو", "menu")])
MAIN_KB = kb(
    [("أضف رقم", "addnum")],
    [("📥 الشات اللي هناخد منه", "setsrc")],
    [("📤 الشات اللي هننقل له", "setdst")],
    [("ابدأ النقل", "start")],
    [("تواصل مع المطور", "dev"), ("قناة التحديثات", "channel")],
)
CONFIRM_KB = kb([("ابدأ", "go")], [("إلغاء", "cancel")])
RUN_KB = kb([("إيقاف", "stop")])
NEW_NUMBER_KB = kb([("كمّل برقم جديد", "newnum")], [("خلاص", "cancel")])


# --------------------------------------------------------------------------
# تخزين بسيط (SQLite)
# --------------------------------------------------------------------------


class Store:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS accounts (
                phone TEXT PRIMARY KEY,
                session TEXT NOT NULL,
                api_id INTEGER,
                api_hash TEXT,
                created REAL
            );
            """
        )
        self._db.commit()

    def get(self, key: str, default=None):
        with self._lock:
            row = self._db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key: str, value) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO kv(k, v) VALUES(?, ?) "
                "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                (key, json.dumps(value, ensure_ascii=False)),
            )
            self._db.commit()

    def delete(self, key: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM kv WHERE k=?", (key,))
            self._db.commit()

    def save_account(self, phone: str, session: str, api_id, api_hash) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO accounts(phone, session, api_id, api_hash, created) "
                "VALUES(?,?,?,?,?) ON CONFLICT(phone) DO UPDATE SET "
                "session=excluded.session, api_id=excluded.api_id, api_hash=excluded.api_hash",
                (phone, session, api_id, api_hash, time.time()),
            )
            self._db.commit()

    def account(self, phone: str):
        with self._lock:
            row = self._db.execute(
                "SELECT phone, session, api_id, api_hash FROM accounts WHERE phone=?",
                (phone,),
            ).fetchone()
        if not row:
            return None
        return {"phone": row[0], "session": row[1], "api_id": row[2], "api_hash": row[3]}

    def delete_account(self, phone: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM accounts WHERE phone=?", (phone,))
            self._db.commit()

    def last_account(self):
        with self._lock:
            row = self._db.execute(
                "SELECT phone, session, api_id, api_hash FROM accounts ORDER BY created DESC LIMIT 1"
            ).fetchone()
        if not row:
            return None
        return {"phone": row[0], "session": row[1], "api_id": row[2], "api_hash": row[3]}


# --------------------------------------------------------------------------
# واجهة بوت تيليجرام (HTTP مباشر، من غير مكتبة)
# --------------------------------------------------------------------------


class BotAPI:
    def __init__(self, token: str):
        self.base = API_BASE.format(token=token, method="")
        self.sent_count = 0

    def _call(self, method: str, **params):
        data = json.dumps(params, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.base + method,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=70) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace") or "{}"
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    log.warning("bot api %s -> %s %s", method, exc.code, raw[:200])
                    return {"ok": False, "description": raw[:200]}
            except Exception as exc:  # network hiccup
                log.warning("bot api %s failed: %s", method, exc)
                time.sleep(2)
                continue

            if payload.get("ok"):
                return payload

            desc = str(payload.get("description", ""))
            if payload.get("error_code") == 429:
                wait = int(payload.get("parameters", {}).get("retry_after", 3))
                log.warning("rate limited on %s, sleeping %ss", method, wait)
                time.sleep(wait)
                continue
            if "message is not modified" in desc:
                return {"ok": True, "result": True}
            log.warning("bot api %s error: %s", method, desc)
            return payload
        return {"ok": False}

    async def call(self, method: str, **params):
        return await asyncio.to_thread(self._call, method, **params)

    async def send(self, chat_id: int, text: str, markup: Optional[dict] = None):
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if markup:
            params["reply_markup"] = markup
        res = await self.call("sendMessage", **params)
        if res.get("ok"):
            self.sent_count += 1
        return res.get("result", {}).get("message_id")

    async def edit(self, chat_id: int, message_id: int, text: str, markup: Optional[dict] = None):
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if markup is not None:
            params["reply_markup"] = markup
        await self.call("editMessageText", **params)

    async def answer(self, callback_id: str, text: str = "") -> bool:
        res = await self.call("answerCallbackQuery", callback_query_id=callback_id, text=text)
        return bool(res.get("ok"))

    async def updates(self, offset: int, timeout: int = 30):
        res = await self.call(
            "getUpdates",
            offset=offset,
            timeout=timeout,
            allowed_updates=["message", "callback_query"],
        )
        return res.get("result", []) if res.get("ok") else []


# --------------------------------------------------------------------------
# محرّك النقل
# --------------------------------------------------------------------------


@dataclass
class Pending:
    """رقم مستني كود أو باسورد، مستقل عن باقي الأرقام."""

    phone: str
    client: Any
    hash: str
    created: float = field(default_factory=time.time)
    step: str = "code"
    route: str = "app"


class MoverError(Exception):
    """خطأ بيوقف الشغل ورسالته تتبعت للمستخدم."""


class Restricted(Exception):
    """الرقم اتقيد من تيليجرام (PeerFlood)."""

    def __init__(self, added: int, reason: str, seconds: int = 0):
        super().__init__(reason)
        self.added = added
        self.reason = reason
        self.seconds = seconds


INVITE_RE = re.compile(r"(?:t\.me|telegram\.me|telegram\.dog)/(?:joinchat/|\+)([A-Za-z0-9_-]+)")
USERNAME_RE = re.compile(r"(?:t\.me|telegram\.me|telegram\.dog)/([A-Za-z0-9_]{3,})")


async def resolve_chat(client: TelegramClient, ref: str):
    """يحوّل لينك شات / يوزر لـ entity."""
    ref = (ref or "").strip()
    if not ref:
        raise MoverError("اللينك فاضي.")

    invite = INVITE_RE.search(ref)
    if invite:
        checked = await client(functions.messages.CheckChatInviteRequest(invite.group(1)))
        if isinstance(checked, ChatInviteAlready):
            return checked.chat
        raise MoverError(
            "الحساب مش عضو في الشات ده، فمش قادر أشوف أعضائه. "
            "ادخل الشات بالحساب ده الأول وبعدين ابعت اللينك تاني."
        )

    match = USERNAME_RE.search(ref)
    username = match.group(1) if match else ref.lstrip("@")
    if re.fullmatch(r"-?\d+", username):
        return await client.get_entity(int(username))
    try:
        return await client.get_entity(username)
    except Exception as exc:  # noqa: BLE001 - telethon raises a wide set here
        raise MoverError(f"مش لاقي الشات <code>{html.escape(ref)}</code>.") from exc


async def all_participants(client: TelegramClient, entity) -> list:
    people = []
    async for user in client.iter_participants(entity, aggressive=True):
        people.append(user)
    return people


BUCKET_NAMES = ["أونلاين", "آخر ساعة", "آخر 90 يوم", "قديم", "مخفي"]


def is_online(user) -> bool:
    return isinstance(getattr(user, "status", None), UserStatusOnline)


def rank_bucket(user) -> int:
    """0 أونلاين، 1 آخر ساعة، 2 آخر 90 يوم، 3 قديم، 4 مخفي."""
    status = getattr(user, "status", None)
    if isinstance(status, UserStatusOnline):
        return 0
    if isinstance(status, UserStatusOffline):
        was = getattr(status, "was_online", None)
        age = (time.time() - was.timestamp()) if was else 10 ** 9
        if age <= 3600:
            return 1
        if age <= 90 * 86400:
            return 2
        return 3
    if isinstance(status, UserStatusRecently):
        return 2
    if isinstance(status, (UserStatusLastWeek, UserStatusLastMonth)):
        return 3
    return 4


def rank_sort_key(user):
    status = getattr(user, "status", None)
    was = getattr(status, "was_online", None)
    stamp = was.timestamp() if was else 0
    return (rank_bucket(user), -stamp)


async def add_member(client: TelegramClient, dest, user):
    """None لو اتضاف فعلاً، أو سبب رفض تيليجرام الصامت (missing_invitees)."""
    if isinstance(dest, Chat):
        result = await client(
            functions.messages.AddChatUserRequest(chat_id=dest.id, user_id=user, fwd_limit=0)
        )
    else:
        result = await client(functions.channels.InviteToChannelRequest(channel=dest, users=[user]))

    missing = getattr(result, "missing_invitees", None) or []
    for entry in missing:
        if getattr(entry, "user_id", None) == user.id:
            if getattr(entry, "premium_would_allow_invite", False):
                return "premium_would_allow_invite"
            if getattr(entry, "premium_required_for_pm", False):
                return "premium_required_for_pm"
            return "missing_invitees"
    return None


SOFT_ERRORS = (
    errors.UserPrivacyRestrictedError,
    errors.UserNotMutualContactError,
    errors.UserChannelsTooMuchError,
    errors.UsersTooMuchError,
    errors.UserAlreadyParticipantError,
    errors.UserKickedError,
    errors.UserBannedInChannelError,
    errors.InputUserDeactivatedError,
    errors.UserDeactivatedBanError,
)


@dataclass
class Hooks:
    on_start: Optional[Callable[[int], Awaitable[None]]] = None
    on_added: Optional[Callable[[str, int], Awaitable[None]]] = None
    on_progress: Optional[Callable[[dict], Awaitable[None]]] = None
    on_wait: Optional[Callable[[int], Awaitable[None]]] = None
    on_bucket: Optional[Callable[[str, int], Awaitable[None]]] = None


@dataclass
class Job:
    source: str
    dest: str
    processed: list[int] = field(default_factory=list)
    added: int = 0
    skipped: int = 0
    offline: int = 0
    failed: int = 0
    status: str = "idle"
    reasons: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "Job":
        return cls(
            source=data.get("source", ""),
            dest=data.get("dest", ""),
            processed=list(data.get("processed", [])),
            added=int(data.get("added", 0)),
            skipped=int(data.get("skipped", 0)),
            offline=int(data.get("offline", 0)),
            failed=int(data.get("failed", 0)),
            status=data.get("status", "idle"),
            reasons=dict(data.get("reasons", {})),
        )

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "dest": self.dest,
            "processed": self.processed,
            "added": self.added,
            "skipped": self.skipped,
            "offline": self.offline,
            "failed": self.failed,
            "status": self.status,
            "reasons": self.reasons,
        }


class Mover:
    """بينفّذ عملية نقل واحدة. بيقدر يكمّل من نفس النقطة بعد التوقف."""

    def __init__(self, cfg: Config, client: TelegramClient, job: Job, hooks: Hooks, store: Store):
        self.cfg = cfg
        self.client = client
        self.job = job
        self.hooks = hooks
        self.store = store
        self.stop_requested = False

    def _persist(self) -> None:
        self.store.set("job", self.job.as_dict())

    async def run(self) -> Job:
        job = self.job
        job.status = "running"
        self._persist()

        source = await resolve_chat(self.client, job.source)
        dest = await resolve_chat(self.client, job.dest)

        dest_ids = {u.id for u in await all_participants(self.client, dest)}
        log.info("destination has %s members", len(dest_ids))

        people = [u for u in await all_participants(self.client, source)
                  if not getattr(u, "bot", False) and not getattr(u, "deleted", False)
                  and not getattr(u, "is_self", False)]
        buckets = [0] * len(BUCKET_NAMES)
        groups = [[] for _ in BUCKET_NAMES]
        for person in people:
            idx = rank_bucket(person)
            buckets[idx] += 1
            groups[idx].append(person)
        for group in groups:
            group.sort(key=rank_sort_key)
        self.buckets = buckets
        ordered = [person for group in groups for person in group]
        self.dest_entity = dest
        self.dest_before = dest_ids
        log.info("source has %s members, buckets=%s", len(people), buckets)

        processed = set(job.processed)
        added_this_run = 0
        since_rest = 0

        try:
            current_bucket = None
            for user in ordered:
                bucket = rank_bucket(user)
                if bucket != current_bucket:
                    current_bucket = bucket
                    if self.hooks.on_bucket:
                        await self.hooks.on_bucket(BUCKET_NAMES[bucket], buckets[bucket])
                if self.stop_requested:
                    job.status = "stopped"
                    break
                if user.id in dest_ids:
                    job.skipped += 1
                    continue
                if user.id in processed:
                    continue

                name = utils.get_display_name(user) or str(user.id)
                try:
                    refusal = await add_member(self.client, dest, user)
                except errors.PeerFloodError:
                    job.status = "restricted"
                    self._persist()
                    raise Restricted(added_this_run, "peerflood")
                except errors.FloodWaitError as exc:
                    if exc.seconds >= 900:
                        job.status = "restricted"
                        self._persist()
                        raise Restricted(added_this_run, "floodwait", seconds=exc.seconds)
                    if self.hooks.on_wait:
                        await self.hooks.on_wait(exc.seconds)
                    await asyncio.sleep(exc.seconds + 2)
                    try:
                        refusal = await add_member(self.client, dest, user)
                    except Exception:  # noqa: BLE001
                        job.failed += 1
                        processed.add(user.id)
                        self._persist()
                        continue
                except SOFT_ERRORS as exc:
                    job.failed += 1
                    name = type(exc).__name__
                    job.reasons[name] = job.reasons.get(name, 0) + 1
                    processed.add(user.id)
                    self._persist()
                    if self.hooks.on_progress:
                        await self.hooks.on_progress(self.snapshot(added_this_run))
                    continue
                except errors.ChatAdminRequiredError as exc:
                    job.status = "error"
                    self._persist()
                    raise MoverError("الحساب مش أدمن في شات الهدف، فمش قادر يضيف.") from exc
                except errors.ChatWriteForbiddenError as exc:
                    # تيليجرام بيرفض الكتابة/الإضافة للحساب نفسه — زي PeerFlood
                    job.status = "restricted"
                    job.reasons["ChatWriteForbiddenError"] = job.reasons.get("ChatWriteForbiddenError", 0) + 1
                    self._persist()
                    raise Restricted(added_this_run, "chatwriteforbidden") from exc
                except Exception as exc:  # noqa: BLE001
                    name = type(exc).__name__
                    log.warning("add failed: %s", name)
                    job.failed += 1
                    job.reasons[name] = job.reasons.get(name, 0) + 1
                    processed.add(user.id)
                    self._persist()
                    if self.hooks.on_progress:
                        await self.hooks.on_progress(self.snapshot(added_this_run))
                    continue

                if refusal:
                    job.failed += 1
                    job.reasons[refusal] = job.reasons.get(refusal, 0) + 1
                    processed.add(user.id)
                    self._persist()
                    if self.hooks.on_progress:
                        await self.hooks.on_progress(self.snapshot(added_this_run))
                    continue

                # نجح
                job.added += 1
                added_this_run += 1
                since_rest += 1
                processed.add(user.id)
                self._persist()
                if self.hooks.on_added:
                    await self.hooks.on_added(name, added_this_run)

                if self.hooks.on_progress:
                    await self.hooks.on_progress(self.snapshot(added_this_run))

                if since_rest >= self.cfg.rest_every:
                    since_rest = 0
                    if self.hooks.on_wait:
                        await self.hooks.on_wait(self.cfg.rest_seconds)
                    await asyncio.sleep(self.cfg.rest_seconds)

                await asyncio.sleep(random.uniform(self.cfg.delay_min, self.cfg.delay_max))

        except Restricted:
            raise
        else:
            if job.status == "running":
                job.status = "done"
        finally:
            self.job.processed = sorted(processed)
            self._persist()

        return job

    async def landed(self, dest, before_ids) -> int:
        """عدد اللي دخل الشات فعلاً — الحقيقة من تيليجرام نفسه."""
        after = {u.id for u in await all_participants(self.client, dest)}
        return len(after - before_ids)

    def snapshot(self, added_this_run: int) -> dict:
        return {
            "added_run": added_this_run,
            "added_total": self.job.added,
            "skipped": self.job.skipped,
            "offline": self.job.offline,
            "failed": self.job.failed,
            "reasons": dict(self.job.reasons),
            "buckets": getattr(self, "buckets", []),
        }


# --------------------------------------------------------------------------
# التطبيق: الأسئلة والأزرار والتشغيل
# --------------------------------------------------------------------------


REASON_LABELS = {
    "UserPrivacyRestrictedError": "خصوصية مقفولة",
    "UserNotMutualContactError": "مش جهة اتصال",
    "UserChannelsTooMuchError": "في قنوات كتير",
    "UsersTooMuchError": "عدد كبير",
    "UserAlreadyParticipantError": "موجود بالفعل",
    "ChatWriteForbiddenError": "ممنوع يكتب/يضيف",
    "ChatAdminRequiredError": "مش أدمن",
    "UserKickedError": "مطرود من الشات",
    "UserBannedInChannelError": "محظور في الشات",
    "InputUserDeactivatedError": "حساب مقفول",
    "UserDeactivatedBanError": "حساب موقوف",
    "FloodWaitError": "استنى (FloodWait)",
    "PeerFloodError": "الرقم متقيد (PeerFlood)",
    "missing_invitees": "تيليجرام رفضه بصمت",
    "premium_would_allow_invite": "محتاج حساب بريميوم",
    "premium_required_for_pm": "محتاج بريميوم للرسايل",
}


def reason_label(name: str) -> str:
    return REASON_LABELS.get(name, name)


ROUTE_LABELS = {
    "app": "كود في التطبيق",
    "sms": "رسالة SMS",
    "call": "مكالمة",
    "other": "طريقة تانية",
}


def route_of(sent) -> str:
    """تيليجرام هو اللي بيختار الطريقة — إحنا بنقراها ونعرضها."""
    kind = type(getattr(sent, "type", None)).__name__
    if kind == "SentCodeTypeApp":
        return "app"
    if kind == "SentCodeTypeSms":
        return "sms"
    if kind in ("SentCodeTypeCall", "SentCodeTypeFlashCall", "SentCodeTypeMissedCall"):
        return "call"
    return "other"


def human_duration(seconds: int) -> str:
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds} ثانية"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} دقيقة" + (f" و{sec} ثانية" if sec else "")
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} ساعة" + (f" و{minutes} دقيقة" if minutes else "")
    days, hours = divmod(hours, 24)
    return f"{days} يوم" + (f" و{hours} ساعة" if hours else "")


def parse_codes(text: str) -> Optional[list]:
    """يسحب الأكواد من أي كلام (تيليجرام أو واتساب) — أي 4-6 أرقام في السطر."""
    codes = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.search(r"\d{8,}", line):
            return None
        codes.extend(re.findall(r"\b\d{4,6}\b", line))
    return codes or None


def normalize_phone(raw: str) -> Optional[str]:
    digits = re.sub(r"[^\d+]", "", raw or "")
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not digits.startswith("+"):
        digits = "+" + digits
    if not re.fullmatch(r"\+[1-9]\d{7,14}", digits):
        return None
    return digits


class App:
    def __init__(self, cfg: Config, store: Store, api: BotAPI):
        self.cfg = cfg
        self.store = store
        self.api = api
        self.owner: Optional[int] = cfg.owner_id or store.get("owner")
        self.chats: dict[int, dict] = {}
        self.clients: dict[int, TelegramClient] = {}
        self.movers: dict[int, Mover] = {}
        self.jobs: dict[int, asyncio.Task] = {}
        self.progress_msgs: dict[int, int] = {}
        self.log_lines: dict[int, list[str]] = {}
        self.pending: dict[int, list] = {}
        self.last_stats: dict[int, dict] = {}

    # ---------------- أدوات ----------------

    def state(self, chat_id: int) -> dict:
        return self.chats.setdefault(chat_id, {"step": "idle"})

    def api_creds(self) -> Optional[tuple[int, str]]:
        if self.cfg.api_id and self.cfg.api_hash:
            return self.cfg.api_id, self.cfg.api_hash
        api_id = self.store.get("api_id")
        api_hash = self.store.get("api_hash")
        if api_id and api_hash:
            return int(api_id), api_hash
        return None

    async def new_client(self, session: str = "") -> TelegramClient:
        api_id, api_hash = self.api_creds()  # type: ignore[misc]
        client = TelegramClient(
            StringSession(session),
            api_id,
            api_hash,
            device_model="Samsung SM-A155F",
            system_version="Android 14",
            app_version="10.14.5",
            lang_code="en",
            system_lang_code="en",
        )
        await client.connect()
        return client

    # ---------------- الرسائل ----------------

    def account_name(self) -> str:
        return self.store.get("account_name") or "مفيش رقم مضاف"

    def saved_chat(self, chat_id: int, which: str) -> dict:
        return self.store.get(f"cfg:{chat_id}:{which}") or {}

    def save_chat(self, chat_id: int, which: str, ref: str, title: str = "") -> None:
        self.store.set(f"cfg:{chat_id}:{which}", {"ref": ref, "title": title or ""})

    def saved_label(self, chat_id: int, which: str) -> str:
        saved = self.saved_chat(chat_id, which)
        return saved.get("title") or saved.get("ref") or "مش متحددة"

    def menu_text(self, chat_id: int, note: str = "") -> str:
        body = (
            f"👤 الحساب: <b>{html.escape(self.account_name())}</b>\n"
            f"📥 الشات اللي هناخد منه: <b>{html.escape(self.saved_label(chat_id, 'source'))}</b>\n"
            f"📤 الشات اللي هننقل له: <b>{html.escape(self.saved_label(chat_id, 'dest'))}</b>\n\n"
            f"{WELCOME_BODY}"
        )
        if note:
            body = f"{note}\n\n{body}"
        return screen("ناقل الأعضاء", body, expandable=True)

    async def send_welcome(self, chat_id: int, note: str = "") -> None:
        await self.api.send(chat_id, self.menu_text(chat_id, note), MAIN_KB)

    def render_progress(self, chat_id: int, header: str = "", extra: str = "") -> str:
        head = header or "<b>النقل شغال…</b>"
        lines = self.log_lines.get(chat_id) or []
        block = "\n".join(lines[-self.cfg.progress_lines :]) or "بدأت…"
        stats = self.last_stats.get(chat_id) or {}
        parts = []
        if stats.get("skipped"):
            parts.append(f"متخطّى {stats['skipped']}")
        buckets = stats.get("buckets") or []
        if buckets:
            dist = " · ".join(f"{name} {count}" for name, count in zip(BUCKET_NAMES, buckets))
            parts.append(f"الترتيب: {dist}")
        if stats.get("failed"):
            reasons = stats.get("reasons") or {}
            top = sorted(reasons.items(), key=lambda kv: -kv[1])[:3]
            detail = " · ".join(f"{reason_label(n)} {c}" for n, c in top)
            parts.append(f"فشل {stats['failed']}" + (f" ({detail})" if detail else ""))
        tail = " · ".join(parts)
        body = f"{head}\n\n<blockquote>{block}</blockquote>"
        if tail:
            body += f"\n\n{tail}"
        return body + extra

    async def update_progress(self, chat_id: int, header: str = "", extra: str = "",
                              markup: Optional[dict] = None) -> None:
        message_id = self.progress_msgs.get(chat_id)
        if not message_id:
            return
        await self.api.edit(chat_id, message_id, self.render_progress(chat_id, header, extra), markup)

    # ---------------- الدخول ----------------

    # ---------------- الأرقام ----------------

    @staticmethod
    def restriction_left(rec: dict):
        """(الثواني الفاضلة، هل المدة معروفة من تيليجرام)."""
        now = time.time()
        if rec.get("seconds"):
            return max(0, int(rec["at"] + int(rec["seconds"]) - now)), True
        return max(0, int(rec["at"] + 24 * 3600 - now)), False

    def restriction_of(self, phone: str):
        rec = self.store.get(f"restricted:{phone}")
        if not rec:
            return None
        left, known = self.restriction_left(rec)
        return {"left": left, "known": known}

    def mark_restricted(self, phone: str, seconds: int = 0) -> None:
        if not phone:
            return
        self.store.set(f"restricted:{phone}", {"at": time.time(), "seconds": int(seconds or 0)})

    # ---------------- الأرقام المستنية (أكثر من رقم في نفس الوقت) ----------------

    def pendings(self, chat_id: int) -> list:
        return self.pending.setdefault(chat_id, [])

    def find_pending(self, chat_id: int, phone: str):
        for item in self.pendings(chat_id):
            if item.phone == phone:
                return item
        return None

    def pending_screen(self, chat_id: int, note: str = ""):
        items = self.pendings(chat_id)
        if not items:
            body = (note + "\n\n" if note else "") + "اضغط «أضف رقم» وابعت الرقم."
            return screen("مفيش أرقام مستنية", body), MAIN_KB
        lines = []
        for item in items:
            mins = int((time.time() - item.created) // 60)
            age = "دلوقتي" if mins < 1 else f"من {mins} دقيقة"
            state = "مستني الباسورد" if item.step == "2fa" else "مستني الكود"
            route = ROUTE_LABELS.get(item.route, ROUTE_LABELS["other"])
            lines.append(f"📱 <code>{html.escape(item.phone)}</code> — {state} ({age}) · {route}")
        body = "\n".join(lines)
        body += "\n\nالكود اللي يوصلك ابعته هنا وأنا أعرف هو لمين، أو دوس على الرقم الأول."
        rows = []
        for i, item in enumerate(items):
            route = ROUTE_LABELS.get(item.route, ROUTE_LABELS["other"])
            rows.append([(f"📱 {item.phone} · {route}", f"pick:{i}")])
            rows.append([("ابعت على SMS", f"sms:{i}"), ("ابعت بمكالمة", f"call:{i}")])
            rows.append([
                ("ابعت تاني", f"rs:{i}"),
                ("الكود موصلش", f"miss:{i}"),
                ("امسح", f"dr:{i}"),
            ])
        rows.append([("أضف رقم", "addnum")])
        rows.append([("المنيو", "menu")])
        text = screen("أرقام مستنية", (note + "\n\n" if note else "") + body)
        return text, kb(*rows)

    async def show_pending(self, chat_id: int, note: str = "") -> None:
        text, markup = self.pending_screen(chat_id, note)
        await self.api.send(chat_id, text, markup)

    async def add_number(self, chat_id: int, phone: str, quiet: bool = False) -> None:
        st = self.state(chat_id)
        if st.get("replace_account"):
            st["old_phone"] = self.store.get("active_phone") or ""
        st["step"] = "code"
        st.pop("picked", None)

        if self.find_pending(chat_id, phone):
            if not quiet:
                await self.show_pending(chat_id, f"الرقم <code>{html.escape(phone)}</code> مستني بالفعل.")
            return

        restricted = self.restriction_of(phone)
        if restricted and restricted["left"] > 0 and not st.pop("force_code", False):
            extra = (f"\n⏳ فاضل <b>{human_duration(restricted['left'])}</b>." if restricted["known"]
                     else "\nاستنى لحد ما يتفك.")
            await self.api.send(chat_id, NUMBER_RESTRICTED + extra, RETRY_KB)
            return
        st.pop("force_code", None)

        acct = self.store.account(phone)
        if acct and acct["session"]:
            try:
                client = await self.new_client(acct["session"])
                if await client.is_user_authorized():
                    me = await client.get_me()
                    self.clients[chat_id] = client
                    st["me"] = utils.get_display_name(me)
                    self.store.set("account_name", st["me"])
                    self.store.set("active_phone", phone)
                    st["step"] = "idle"
                    await self.api.send(
                        chat_id,
                        screen("الرقم جاهز",
                               f"الرقم ده سليم يا معلم ومسجل عندي بالفعل: <b>{html.escape(st['me'] or phone)}</b>\n"
                               "اضغط «ابدأ النقل» وقت ما تحب."),
                        MAIN_KB,
                    )
                    return
            except Exception as exc:  # noqa: BLE001
                log.info("stored session unusable: %s", exc)

        if not self.api_creds():
            st["step"] = "api_id"
            st["pending_phone"] = phone
            await self.api.send(
                chat_id,
                "محتاج مرة واحدة بس بيانات التطبيق من my.telegram.org:\nابعت <b>api_id</b> (أرقام).",
            )
            return

        await self.send_code(chat_id, phone, quiet=quiet)

    async def add_many(self, chat_id: int, phones: list) -> None:
        """لصقة أرقام: يطلب كود لكل واحد ويجمعهم في رسالة واحدة."""
        added, skipped = [], []
        for ph in phones:
            if self.find_pending(chat_id, ph) or self.store.account(ph):
                skipped.append(ph)
                continue
            await self.add_number(chat_id, ph, quiet=True)
            if self.find_pending(chat_id, ph):
                added.append(ph)
            else:
                skipped.append(ph)
        note = f"بعتّ كود لـ <b>{len(added)}</b> رقم."
        if skipped:
            note += f"\nاتخطى {len(skipped)} (مضاف قبل كده أو مش مقبول)."
        await self.show_pending(chat_id, note)

    async def send_code(self, chat_id: int, phone: str, resend: bool = False,
                        quiet: bool = False, want: str = "app") -> None:
        """want: الطريق اللي بنطلبه (app / sms / call). تيليجرام هو اللي بيقرر في الآخر."""
        st = self.state(chat_id)
        existing = self.find_pending(chat_id, phone)
        try:
            if existing:
                if want in ("sms", "call"):
                    try:
                        await existing.client(
                            ReportMissingCodeRequest(
                                phone_number=phone, phone_code_hash=existing.hash, mnc=""
                            )
                        )
                    except Exception as exc:  # noqa: BLE001
                        log.info("report missing failed: %s", exc)
                sent = await existing.client(
                    ResendCodeRequest(phone_number=phone, phone_code_hash=existing.hash)
                )
                if getattr(sent, "phone_code_hash", None):
                    existing.hash = sent.phone_code_hash
                existing.route = route_of(sent)
                got = ROUTE_LABELS.get(existing.route, ROUTE_LABELS["other"])
                asked = ROUTE_LABELS.get(want, ROUTE_LABELS["other"])
                note = f"اتبعت على <code>{html.escape(phone)}</code> — الطريق: <b>{got}</b>."
                if want in ("sms", "call") and existing.route != want:
                    note += f"\nطلبت {asked}، بس تيليجرام اختار {got} — مفيش طريقة نجبره من هنا."
                await self.show_pending(chat_id, note)
                return

            client = await self.new_client()
            sent = await client.send_code_request(phone)
        except errors.FloodWaitError as exc:
            self.mark_restricted(phone, exc.seconds)
            await self.api.send(
                chat_id,
                NUMBER_RESTRICTED + f"\n⏳ تيليجرام قال استنى <b>{human_duration(exc.seconds)}</b>.",
                RETRY_KB,
            )
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("send_code failed: %s", exc)
            await self.api.send(chat_id, f"مش عارف أبعت الكود: <code>{html.escape(str(exc))}</code>")
            return

        route = route_of(sent)
        self.pendings(chat_id).append(
            Pending(phone=phone, client=client, hash=sent.phone_code_hash, route=route)
        )
        st["step"] = "code"
        if not quiet:
            await self.show_pending(
                chat_id,
                f"{NUMBER_OK}\n\nالطريق: <b>{ROUTE_LABELS.get(route, ROUTE_LABELS['other'])}</b>.",
            )

    async def submit_code(self, chat_id: int, code: str) -> None:
        st = self.state(chat_id)
        items = self.pendings(chat_id)
        if not items:
            st["step"] = "phone"
            await self.api.send(chat_id, ASK_PHONE, ASK_PHONE_KB)
            return

        picked = st.get("picked")
        if picked:
            target = self.find_pending(chat_id, picked)
            candidates = [target] if target else []
        else:
            candidates = [p for p in items if p.step == "code"]

        tried_wrong = 0
        for item in candidates:
            try:
                await item.client.sign_in(phone=item.phone, code=code, phone_code_hash=item.hash)
            except errors.SessionPasswordNeededError:
                item.step = "2fa"
                st["picked"] = item.phone
                st["step"] = "2fa"
                await self.api.send(chat_id, ASK_PASSWORD)
                return
            except errors.PhoneCodeInvalidError:
                tried_wrong += 1
                continue
            except errors.PhoneCodeExpiredError:
                continue
            except errors.FloodWaitError as exc:
                await self.api.send(
                    chat_id,
                    screen("استنى شوية", f"تيليجرام قال استنى <b>{human_duration(exc.seconds)}</b> قبل أي محاولة تانية."),
                )
                return
            except Exception as exc:  # noqa: BLE001
                log.warning("sign_in failed: %s", type(exc).__name__)
                tried_wrong += 1
                continue
            await self.finish_login(chat_id, item)
            return

        note = "الكود مش مطابق لأي رقم مستني."
        if len(candidates) > 1:
            note += " دوس على الرقم اللي وصله الكود."
        await self.show_pending(chat_id, note)

    async def submit_codes(self, chat_id: int, codes: list) -> None:
        """لصقة أكواد: بيجرب كل كود على الأرقام المستنية، بهدوء وبحد أقصى للمحاولات."""
        st = self.state(chat_id)
        pending = [p for p in self.pendings(chat_id) if p.step == "code"]
        if not pending:
            await self.show_pending(chat_id, "مفيش أرقام مستنية كود.")
            return

        logged, rejected, attempts = [], 0, 0
        max_attempts = max(10, len(pending) * 2)
        for code in codes:
            if attempts >= max_attempts:
                break
            matched = None
            for item in list(pending):
                if attempts >= max_attempts:
                    break
                attempts += 1
                try:
                    await item.client.sign_in(phone=item.phone, code=code, phone_code_hash=item.hash)
                except errors.SessionPasswordNeededError:
                    item.step = "2fa"
                    st["picked"] = item.phone
                    st["step"] = "2fa"
                    await self.api.send(chat_id, ASK_PASSWORD)
                    return
                except errors.PhoneCodeInvalidError:
                    await asyncio.sleep(1.2)  # تهدئة بين المحاولات
                    continue
                except errors.PhoneCodeExpiredError:
                    continue
                except errors.FloodWaitError as exc:
                    note = (f"تيليجرام قال استنى <b>{human_duration(exc.seconds)}</b>.\n"
                            f"اللي فتح قبل كده: {len(logged)} رقم.")
                    await self.show_pending(chat_id, note)
                    return
                except Exception as exc:  # noqa: BLE001
                    log.warning("bulk sign_in failed: %s", type(exc).__name__)
                    continue
                matched = item
                break

            if matched:
                pending.remove(matched)
                await self.finish_login(chat_id, matched, quiet=True)
                logged.append(matched.phone)
            else:
                rejected += 1
            await asyncio.sleep(0.8)

        if not logged:
            await self.show_pending(chat_id, "الأكواد كلها غلط، مفيش ولا رقم فتح.")
            return

        lines = [f"✅ <code>{html.escape(p)}</code> دخل" for p in logged]
        if rejected:
            lines.append(f"❌ {rejected} كود اترفض")
        body = "\n".join(lines) + f"\n\nاتفتح <b>{len(logged)}</b> رقم."
        if self.pendings(chat_id):
            body += f" فاضل {len(self.pendings(chat_id))} مستني."
        await self.show_pending(chat_id, body)

    async def submit_password(self, chat_id: int, password: str) -> None:
        st = self.state(chat_id)
        target = self.find_pending(chat_id, st.get("picked", ""))
        if not target:
            st["step"] = "code"
            await self.show_pending(chat_id, "مفيش رقم مستني باسورد.")
            return
        try:
            await target.client.sign_in(password=password)
        except errors.PasswordHashInvalidError:
            await self.api.send(chat_id, "الباسورد غلط. جرب تاني.")
            return
        await self.finish_login(chat_id, target)

    async def finish_login(self, chat_id: int, item, quiet: bool = False) -> None:
        st = self.state(chat_id)
        client = item.client
        session = client.session.save()
        creds = self.api_creds() or (None, None)
        self.store.save_account(item.phone, session, creds[0], creds[1])
        self.store.delete(f"restricted:{item.phone}")
        me = await client.get_me()
        name = utils.get_display_name(me)
        self.clients[chat_id] = client
        st["me"] = name
        st["phone"] = item.phone
        st["step"] = "idle"
        st.pop("picked", None)
        st.pop("code_pending", None)
        self.store.set("account_name", name)
        self.store.set("active_phone", item.phone)
        self.pendings(chat_id).remove(item)

        replaced = ""
        if st.pop("replace_account", False):
            old = st.pop("old_phone", "")
            if old and old != item.phone:
                self.store.delete_account(old)
                replaced = old

        job = self.store.get("job") or {}
        if replaced:
            note = f"الرقم اتغير من <code>{html.escape(replaced)}</code> لـ <code>{html.escape(item.phone)}</code>.\n"
            if self.saved_chat(chat_id, "source") and self.saved_chat(chat_id, "dest"):
                note += "الشاتين محفوظين زي ما هما.\n"
            if job.get("added"):
                note += f"النقل هيكمل من نفس النقطة ({job['added']} اتحفظوا قبل كده)."
            await self.api.send(chat_id, screen("الرقم اتغير ✅", note), RESUME_KB)
            return

        if st.pop("resume_after_login", False) and job:
            await self.api.send(chat_id, "الرقم جاهز ✅ هكمّل من نفس النقطة.")
            await self.resume_job(chat_id)
            return

        if quiet:
            return
        note = f"الرقم <b>{html.escape(name or item.phone)}</b> دخل ✅"
        if self.pendings(chat_id):
            await self.show_pending(chat_id, note + "\nفاضل أرقام تانية مستنية الكود.")
        else:
            await self.send_welcome(chat_id, note)

    # ---------------- الشاتات ----------------

    async def save_chat_link(self, chat_id: int, which: str, text: str) -> None:
        st = self.state(chat_id)
        client = self.clients.get(chat_id)
        title = ""
        if client:
            try:
                entity = await resolve_chat(client, text)
                title = getattr(entity, "title", "") or ""
            except MoverError as exc:
                await self.api.send(chat_id, screen("مش لاقي الشات", str(exc)), MAIN_KB)
                return
            except Exception as exc:  # noqa: BLE001
                await self.api.send(
                    chat_id,
                    screen("مش لاقي الشات", f"<code>{html.escape(str(exc))}</code>"),
                    MAIN_KB,
                )
                return
        self.save_chat(chat_id, which, text.strip(), title)
        st["step"] = "idle"
        label = "الشات اللي هناخد منه" if which == "source" else "الشات اللي هننقل له"
        await self.send_welcome(chat_id, note=f"اتحفظت ✅ {label}: <b>{html.escape(title or text.strip())}</b>")

    async def take_source(self, chat_id: int, text: str) -> None:
        await self.save_chat_link(chat_id, "source", text)

    async def take_dest(self, chat_id: int, text: str) -> None:
        await self.save_chat_link(chat_id, "dest", text)

    # ---------------- التشغيل ----------------

    async def start_job(self, chat_id: int) -> None:
        """«ابدأ النقل»: يتأكد من الرقم والقناتين المحفوظين ويعرض التأكيد."""
        st = self.state(chat_id)
        if not self.clients.get(chat_id):
            st["step"] = "idle"
            await self.send_welcome(chat_id, "محتاج رقم مسجل الأول — اضغط «أضف رقم».")
            return

        src = self.saved_chat(chat_id, "source")
        dst = self.saved_chat(chat_id, "dest")
        if not src:
            st["step"] = "source"
            await self.api.send(chat_id, ASK_SOURCE, MAIN_KB)
            return
        if not dst:
            st["step"] = "dest"
            await self.api.send(chat_id, ASK_DEST, MAIN_KB)
            return

        st["step"] = "confirm"
        st["source_ref"] = src["ref"]
        st["dest_ref"] = dst["ref"]
        await self.api.send(
            chat_id,
            CONFIRM.format(
                src=html.escape(src.get("title") or src["ref"]),
                dst=html.escape(dst.get("title") or dst["ref"]),
                phone=html.escape(st.get("phone") or self.account_name()),
            ),
            CONFIRM_KB,
        )

    async def go_job(self, chat_id: int) -> None:
        """بعد ما يدوس «ابدأ»: يشغّل النقل على القناتين المحفوظتين."""
        st = self.state(chat_id)
        client = self.clients.get(chat_id)
        src = self.saved_chat(chat_id, "source")
        dst = self.saved_chat(chat_id, "dest")
        if not client or not src or not dst:
            await self.start_job(chat_id)
            return

        phone = st.get("phone") or self.store.get("active_phone") or ""
        blocked = self.restriction_of(phone)
        if blocked and blocked["left"] > 0:
            extra = (f"\n⏳ فاضل <b>{human_duration(blocked['left'])}</b>." if blocked["known"]
                     else "\nاستنى لحد ما يتفك (تيليجرام مش بيقول المدة)، أو كمّل برقم تاني.")
            await self.api.send(
                chat_id,
                NUMBER_RESTRICTED + "\nمش هحاول أضيف على الرقم ده وهو متقيد." + extra,
                NEW_NUMBER_KB,
            )
            st["step"] = "restricted"
            return

        saved = self.store.get("job") or {}
        resumable = (
            saved.get("source") == src["ref"]
            and saved.get("dest") == dst["ref"]
            and saved.get("status") in ("running", "restricted", "stopped")
        )
        job = Job.from_dict(saved) if resumable else Job(source=src["ref"], dest=dst["ref"])

        self.log_lines[chat_id] = []
        self.last_stats[chat_id] = {}
        st["step"] = "running"
        message_id = await self.api.send(chat_id, self.render_progress(chat_id), RUN_KB)
        self.progress_msgs[chat_id] = message_id

        mover = Mover(self.cfg, client, job, self.hooks(chat_id), self.store)
        self.movers[chat_id] = mover
        task = asyncio.create_task(self._run_job(chat_id, mover))
        self.jobs[chat_id] = task

    async def resume_job(self, chat_id: int) -> None:
        saved = self.store.get("job") or {}
        if saved.get("source"):
            self.save_chat(chat_id, "source", saved["source"])
        if saved.get("dest"):
            self.save_chat(chat_id, "dest", saved["dest"])
        self.state(chat_id)["step"] = "confirm"
        await self.go_job(chat_id)

    def hooks(self, chat_id: int) -> Hooks:
        async def on_added(name: str, count: int) -> None:
            lines = self.log_lines.setdefault(chat_id, [])
            lines.append(f"تمت إضافة {html.escape(name)} · {count}")
            await self.update_progress(chat_id, markup=RUN_KB)

        async def on_progress(stats: dict) -> None:
            self.last_stats[chat_id] = stats

        async def on_bucket(name: str, count: int) -> None:
            lines = self.log_lines.setdefault(chat_id, [])
            lines.append(f"— {name} ({count}) —")
            await self.update_progress(chat_id, markup=RUN_KB)

        async def on_wait(seconds: int) -> None:
            await self.update_progress(
                chat_id, extra=f"\n\n⏳ مستني {human_duration(seconds)}…", markup=RUN_KB
            )

        return Hooks(on_added=on_added, on_progress=on_progress, on_wait=on_wait, on_bucket=on_bucket)

    async def _landed(self, mover: Mover):
        try:
            return await mover.landed(mover.dest_entity, mover.dest_before)
        except Exception as exc:  # noqa: BLE001
            log.warning("landed check failed: %s", type(exc).__name__)
            return None

    async def _run_job(self, chat_id: int, mover: Mover) -> None:
        try:
            await mover.run()
        except Restricted as exc:
            landed = await self._landed(mover)
            log.info("job stopped: restricted added=%s landed=%s", mover.job.added, landed)
            await self.on_restricted(chat_id, exc, landed)
        except MoverError as exc:
            await self.update_progress(chat_id, header="<b>وقفت</b>", extra=f"\n\n{exc}", markup=MAIN_KB)
            self.state(chat_id)["step"] = "idle"
        except asyncio.CancelledError:
            await self.update_progress(chat_id, header="<b>وقفت</b>", markup=MAIN_KB)
            self.state(chat_id)["step"] = "idle"
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("job failed")
            await self.update_progress(
                chat_id,
                header="<b>حصل خطأ فوقفت</b>",
                extra=f"\n\n<code>{html.escape(str(exc))[:300]}</code>",
                markup=MAIN_KB,
            )
            self.state(chat_id)["step"] = "idle"
        else:
            job = mover.job
            landed = await self._landed(mover)
            log.info("job done: added=%s landed=%s skipped=%s failed=%s reasons=%s",
                     job.added, landed, job.skipped, job.failed, job.reasons)
            extra = f"\n\nضفت <b>{job.added}</b>"
            if landed is not None:
                extra += f" · وصلوا فعلاً <b>{landed}</b>"
            extra += f" · متخطّى {job.skipped} · فشل {job.failed}"
            if job.reasons:
                extra += "\n" + " · ".join(
                    f"{reason_label(n)} {c}" for n, c in sorted(job.reasons.items(), key=lambda kv: -kv[1])
                )
            if landed is not None and landed < job.added:
                extra += "\nتيليجرام قبل الطلب ورفض الباقي من غير ما يقول."
            await self.update_progress(chat_id, header="<b>خلصت</b>", extra=extra, markup=MAIN_KB)
            self.state(chat_id)["step"] = "idle"
            self.store.delete("job")
        finally:
            self.jobs.pop(chat_id, None)

    async def on_restricted(self, chat_id: int, exc: Restricted, landed=None) -> None:
        st = self.state(chat_id)
        phone = st.get("phone", "")
        self.mark_restricted(phone, getattr(exc, "seconds", 0) or 0)
        seconds = getattr(exc, "seconds", 0) or 0
        if landed is not None:
            extra = f"\nاللي وصل فعلاً للشات: <b>{landed}</b>."
        else:
            extra = ""
        if seconds:
            extra += f"\n⏳ تيليجرام قال استنى <b>{human_duration(seconds)}</b>."
        else:
            extra += "\nاستنى لحد ما يتفك (تيليجرام مش بيقول المدة)، أو كمّل برقم تاني."
        await self.update_progress(
            chat_id,
            header="<b>الرقم ده متقيد إضافة يا معلم</b>",
            extra=extra,
            markup=NEW_NUMBER_KB,
        )
        st["step"] = "restricted"

    # ---------------- الأزرار ----------------

    async def on_callback(self, cb: dict) -> None:
        data = cb.get("data", "")
        chat_id = cb["message"]["chat"]["id"]
        user_id = cb["from"]["id"]
        answered = await self.api.answer(cb.get("id", ""))
        sent_before = getattr(self.api, "sent_count", 0)
        if not self.is_owner(user_id):
            await self.api.send(chat_id, DENY)
            return

        st = self.state(chat_id)
        if data.startswith(("pick:", "rs:", "dr:", "miss:", "sms:", "call:")):
            kind, _, idx = data.partition(":")
            items = self.pendings(chat_id)
            try:
                item = items[int(idx)]
            except (ValueError, IndexError):
                return
            if kind == "pick":
                st["picked"] = item.phone
                st["step"] = "2fa" if item.step == "2fa" else "code"
                if st.get("code_pending"):
                    await self.submit_code(chat_id, st.pop("code_pending"))
                else:
                    await self.api.send(
                        chat_id,
                        screen("الكود", f"ابعت الكود اللي وصلك على <code>{html.escape(item.phone)}</code>."),
                    )
            elif kind == "rs":
                await self.send_code(chat_id, item.phone, resend=True)
            elif kind in ("sms", "call"):
                await self.send_code(chat_id, item.phone, resend=True, want=kind)
            elif kind == "miss":
                try:
                    await item.client(
                        ReportMissingCodeRequest(
                            phone_number=item.phone, phone_code_hash=item.hash, mnc=""
                        )
                    )
                    note = (f"بلّغت تيليجرام إن كود <code>{html.escape(item.phone)}</code> موصلش. "
                            "دوس «ابعت تاني» — ساعات المرة اللي بعدها بتيجي SMS أو مكالمة.")
                except Exception as exc:  # noqa: BLE001
                    log.warning("report missing code failed: %s", exc)
                    note = "تيليجرام رفض البلاغ دلوقتي. جرب «ابعت تاني»."
                await self.show_pending(chat_id, note)
            else:
                try:
                    await item.client.disconnect()
                except Exception:  # noqa: BLE001
                    pass
                items.remove(item)
                st.pop("picked", None)
                await self.show_pending(chat_id, f"مسحت الرقم <code>{html.escape(item.phone)}</code>.")
            return

        if data == "addnum":
            st["step"] = "phone"
            st.pop("replace_account", None)
            await self.api.send(chat_id, ASK_PHONE, ASK_PHONE_KB)
        elif data == "swapnum":
            st["replace_account"] = True
            st["step"] = "phone"
            await self.api.send(
                chat_id,
                screen(
                    "تغيير الرقم",
                    "ابعت الرقم الجديد. هسجله مكان القديم وأمسح جلسته، "
                    "والشاتين المحفوظين والنقل هيفضلوا زي ما هما.",
                ),
                MAIN_KB,
            )
        elif data == "resume":
            await self.resume_job(chat_id)
        elif data == "menu":
            st["step"] = "idle"
            await self.send_welcome(chat_id)
        elif data == "force":
            st["force_code"] = True
            st["step"] = "phone"
            await self.api.send(chat_id, ASK_PHONE, MAIN_KB)
        elif data == "start":
            await self.start_job(chat_id)
        elif data in ("setsrc", "setdst"):
            which = "source" if data == "setsrc" else "dest"
            title = "الشات اللي هناخد منه" if which == "source" else "الشات اللي هننقل له"
            saved = self.saved_chat(chat_id, which)
            if not saved:
                st["step"] = which
                await self.api.send(chat_id, ASK_SOURCE if which == "source" else ASK_DEST, MAIN_KB)
                return
            await self.api.send(
                chat_id,
                screen(title, f"الحالي: <b>{html.escape(self.saved_label(chat_id, which))}</b>"),
                chat_kb(which),
            )
        elif data in ("edit:source", "edit:dest"):
            which = "source" if data == "edit:source" else "dest"
            st["step"] = which
            await self.api.send(chat_id, ASK_SOURCE if which == "source" else ASK_DEST, MAIN_KB)
        elif data == "dev":
            await self.api.send(chat_id, f"كلم المطور: @{self.cfg.dev_username}")
        elif data == "channel":
            if self.cfg.updates_url:
                await self.api.send(chat_id, f"قناة التحديثات: {self.cfg.updates_url}")
            else:
                await self.api.send(chat_id, "قناة التحديثات لسه ما اتعملتش.")
        elif data == "go":
            await self.go_job(chat_id)
        elif data == "stop":
            mover = self.movers.get(chat_id)
            task = self.jobs.get(chat_id)
            if not mover and not task:
                await self.api.send(chat_id, screen("مفيش نقل شغال", "مفيش عملية شغالة دلوقتي."), MAIN_KB)
            if mover:
                mover.stop_requested = True
            if task:
                task.cancel()
        elif data == "newnum":
            st["resume_after_login"] = True
            st["step"] = "phone"
            await self.api.send(chat_id, ASK_PHONE)
        elif data == "cancel":
            st["step"] = "idle"
            await self.api.send(chat_id, screen("تمام", "وقفت."), MAIN_KB)

        if not answered and getattr(self.api, "sent_count", 0) == sent_before:
            await self.api.send(chat_id, screen("تم", "نفّذت اللي دوست عليه."), MAIN_KB)

    # ---------------- الرسائل ----------------

    def is_owner(self, user_id: int) -> bool:
        if self.owner is None:
            self.owner = user_id
            self.store.set("owner", user_id)
            log.info("owner claimed")
        return user_id == self.owner

    async def on_message(self, msg: dict) -> None:
        chat_id = msg["chat"]["id"]
        user_id = msg.get("from", {}).get("id", chat_id)
        text = (msg.get("text") or "").strip()
        if not self.is_owner(user_id):
            await self.api.send(chat_id, DENY)
            return
        cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        if cmd in ("/start", "/menu"):
            self.state(chat_id)["step"] = "idle"
            await self.send_welcome(chat_id)
            return
        if cmd == "/addnum":
            self.state(chat_id)["step"] = "phone"
            await self.api.send(chat_id, ASK_PHONE, MAIN_KB)
            return
        if cmd == "/run":
            await self.start_job(chat_id)
            return
        if cmd == "/dev":
            await self.api.send(chat_id, screen("المطور", f"كلم المطور: @{self.cfg.dev_username}"))
            return
        if cmd == "/channel":
            if self.cfg.updates_url:
                await self.api.send(chat_id, screen("قناة التحديثات", self.cfg.updates_url))
            else:
                await self.api.send(chat_id, screen("قناة التحديثات", "قناة التحديثات لسه ما اتعملتش."))
            return
        if not text:
            return

        st = self.state(chat_id)
        step = st.get("step", "idle")

        # لو فيه أرقام مستنية، أي رسالة أرقام قصيرة تتحسب كود/أكواد
        if step not in ("api_id", "api_hash", "2fa", "source", "dest"):
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if len(lines) > 1:
                pasted = [normalize_phone(ln) for ln in lines]
                if all(pasted):
                    await self.add_many(chat_id, pasted)
                    return
                codes = parse_codes(text)
                if codes and self.pendings(chat_id):
                    if len(codes) > 1:
                        await self.submit_codes(chat_id, codes)
                    else:
                        await self.submit_code(chat_id, codes[0])
                    return
            codes = parse_codes(text)
            if self.pendings(chat_id) and codes:
                await self.submit_code(chat_id, codes[0])
                return

        if step in ("phone", "code", "pick"):
            digits = re.sub(r"\D", "", text)
            phone = normalize_phone(text)
            looks_like_phone = bool(phone) and (
                text.strip().startswith(("+", "00")) or len(digits) >= 8
            )
            if len(lines) > 1 and all(re.fullmatch(r"\d{4,8}", ln) for ln in lines):
                await self.submit_codes(chat_id, lines)
                return
            if looks_like_phone:
                await self.add_number(chat_id, phone)
                return
            if digits and len(digits) <= 8:
                await self.submit_code(chat_id, digits)
                return
            await self.api.send(
                chat_id,
                screen(
                    "مش مفهوم",
                    "ابعت الكود (أرقام) أو رقم جديد بكود دولته:\n<code>+201012345678</code> أو <code>+447700900123</code>",
                ),
                MAIN_KB,
            )
        elif step == "api_id":
            if not re.fullmatch(r"\d{3,12}", text):
                await self.api.send(chat_id, "api_id أرقام بس.")
                return
            st["api_id_tmp"] = int(text)
            st["step"] = "api_hash"
            await self.api.send(chat_id, "ابعت <b>api_hash</b>.")
        elif step == "api_hash":
            self.store.set("api_id", st.pop("api_id_tmp", 0))
            self.store.set("api_hash", text)
            await self.send_code(chat_id, st.pop("pending_phone", st.get("phone", "")))
        elif step == "2fa":
            await self.submit_password(chat_id, text)
        elif step == "source":
            await self.take_source(chat_id, text)
        elif step == "dest":
            await self.take_dest(chat_id, text)
        elif step == "running":
            await self.api.send(chat_id, "النقل شغال. لو عايز توقفه اضغط «إيقاف» فوق.")
        else:
            await self.api.send(chat_id, "اضغط «ابدأ النقل» ونمشي.", MAIN_KB)

    # ---------------- الحلقة الرئيسية ----------------

    async def poll(self) -> None:
        offset = int(self.store.get("update_offset", 0) or 0)
        last_beat = 0.0
        while True:
            if time.time() - last_beat > 60:
                last_beat = time.time()
                self.store.set("heartbeat", last_beat)
            try:
                updates = await self.api.updates(offset, timeout=30)
            except Exception as exc:  # noqa: BLE001
                log.warning("poll failed: %s", exc)
                await asyncio.sleep(3)
                continue
            if updates and not getattr(self, "_seen_first_batch", False):
                log.info("pending updates on startup: %s", len(updates))
                self._seen_first_batch = True
            for upd in updates:
                offset = max(offset, int(upd["update_id"]) + 1)
                try:
                    if "callback_query" in upd:
                        log.info("button: %s", upd["callback_query"].get("data"))
                        await self.on_callback(upd["callback_query"])
                    elif "message" in upd:
                        log.info("message received")
                        await self.on_message(upd["message"])
                except Exception:  # noqa: BLE001
                    log.exception("update handler failed")
                finally:
                    self.store.set("update_offset", offset)
            if not updates:
                await asyncio.sleep(0.5)


# --------------------------------------------------------------------------
# فحص صحة بسيط للمنصات اللي بتطلب بورت
# --------------------------------------------------------------------------


def start_health_server(port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("mover bot is running".encode())

        def log_message(self, *args):  # silence
            pass

    server = HTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("health server on :%s", port)


async def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = Config.from_env()
    if not cfg.bot_token:
        raise SystemExit("BOT_TOKEN مطلوب.")

    port = os.environ.get("PORT", "").strip()
    if port.isdigit():
        start_health_server(int(port))

    store = Store(os.path.join(cfg.data_dir, "moverbot.sqlite3"))
    api = BotAPI(cfg.bot_token)
    app = App(cfg, store, api)

    me = await api.call("getMe")
    log.info("bot up as @%s", me.get("result", {}).get("username"))
    await api.call("setMyCommands", commands=COMMANDS)
    await app.poll()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
