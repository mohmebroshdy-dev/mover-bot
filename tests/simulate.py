#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""محاكاة كاملة للبوت من غير تيليجرام — الأزرار، الأرقام، الكود، 2FA، والتشغيل."""

import asyncio
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mover_bot as mb
from telethon import errors
from telethon.tl.types import Channel, User, UserStatusOffline, UserStatusOnline, UserStatusRecently
from telethon.tl.types.auth import SentCodeTypeApp, SentCodeTypeSms

ONLINE = UserStatusOnline(expires=None)
OFFLINE = UserStatusOffline(was_online=None)
OWNER = 555


def user(uid, name, online=True, bot=False):
    return User(id=uid, first_name=name, status=ONLINE if online else OFFLINE, bot=bot)


# --------------------------- بدائل تيليجرام ---------------------------


class FakeSession:
    def __init__(self, value="sess"):
        self.value = value

    def save(self):
        return self.value


class FakeClient:
    def __init__(self, members=None, needs_2fa=False, code_hash="hash", authorized=True, expected_code="12345"):
        self.members = members or []
        self.needs_2fa = needs_2fa
        self.code_hash = code_hash
        self.authorized = authorized
        self.expected_code = expected_code
        self.phone = None
        self.session = FakeSession()
        self.dest_members = []

    async def connect(self):
        return None

    async def is_user_authorized(self):
        return self.authorized

    async def send_code_request(self, phone, force_sms=False):
        from types import SimpleNamespace

        self.phone = phone
        self.force_sms = force_sms
        return SimpleNamespace(phone_code_hash=self.code_hash, type=SentCodeTypeApp(length=5))

    async def sign_in(self, phone=None, code=None, phone_code_hash=None, password=None):
        if code is not None:
            if code != self.expected_code:
                raise errors.PhoneCodeInvalidError(request=None)
            if self.needs_2fa:
                raise errors.SessionPasswordNeededError(request=None)
        self.authorized = True

    async def disconnect(self):
        return None

    async def get_me(self):
        return User(id=1, first_name="بلاك")

    async def get_entity(self, ref):
        return Channel(id=9, title=str(ref), photo=None, date=None, megagroup=True)

    async def iter_participants(self, entity, aggressive=True):
        for m in self.members:
            yield m

    async def __call__(self, request):
        from types import SimpleNamespace

        return SimpleNamespace(phone_code_hash=self.code_hash, type=SentCodeTypeSms(length=5))


class FakeAPI:
    def __init__(self, answer_ok=True):
        self.sent = []
        self.edited = []
        self._mid = 100
        self.answer_ok = answer_ok
        self.sent_count = 0

    async def send(self, chat_id, text, markup=None):
        self._mid += 1
        self.sent_count += 1
        self.sent.append({"chat": chat_id, "text": text, "markup": markup, "id": self._mid})
        return self._mid

    async def edit(self, chat_id, message_id, text, markup=None):
        self.edited.append({"chat": chat_id, "id": message_id, "text": text, "markup": markup})

    async def answer(self, callback_id, text=""):
        return self.answer_ok

    def last(self):
        return self.sent[-1]["text"]


class FakeStore:
    def __init__(self):
        self.data = {}
        self.accounts = {}

    def get(self, k, default=None):
        return self.data.get(k, default)

    def set(self, k, v):
        self.data[k] = v

    def delete(self, k):
        self.data.pop(k, None)

    def save_account(self, phone, session, api_id, api_hash):
        self.accounts[phone] = {"phone": phone, "session": session, "api_id": api_id, "api_hash": api_hash}

    def account(self, phone):
        return self.accounts.get(phone)

    def delete_account(self, phone):
        self.accounts.pop(phone, None)

    def last_account(self):
        return next(reversed(self.accounts.values()), None) if self.accounts else None


def make_app(client_factory, store=None):
    cfg = mb.Config(bot_token="x", owner_id=OWNER, api_id=123, api_hash="abc",
                    delay_min=0, delay_max=0, dev_username="Mr_ll7ll", updates_url="https://t.me/updates")
    api = FakeAPI()
    store = store or FakeStore()
    app = mb.App(cfg, store, api)
    app.owner = OWNER

    async def new_client(session=""):
        return client_factory()

    app.new_client = new_client
    return app, api, store


async def msg(app, text):
    await app.on_message({"chat": {"id": OWNER}, "from": {"id": OWNER}, "text": text})


async def cb(app, data):
    await app.on_callback({"id": "1", "data": data, "from": {"id": OWNER}, "message": {"chat": {"id": OWNER}}})


# --------------------------- الاختبارات ---------------------------


async def t_menu():
    app, api, _ = make_app(lambda: FakeClient())
    await msg(app, "/start")
    text = api.last()
    assert "أضف رقم" in str(mb.MAIN_KB) and "ابدأ النقل" in str(mb.MAIN_KB)
    assert "ابدأ النقل" in text and "أضف رقم" in text
    assert "<blockquote expandable>" in text, text
    assert "👤 الحساب:" in text and "مفيش رقم مضاف" in text
    print("PASS 1: رسالة الشرح والمنيو (أضف رقم / ابدأ النقل / المطور / التحديثات)")


async def t_add_number_ok_no_2fa():
    app, api, store = make_app(lambda: FakeClient(needs_2fa=False))
    await cb(app, "addnum")
    assert api.last() == mb.ASK_PHONE and "اكتب رقمك" in api.last()
    await msg(app, "01012345678")
    assert "كود دولته" in api.last(), api.last()
    await msg(app, "+201012345678")
    assert "سليم يا معلم" in api.last(), api.last()
    assert "أرقام مستنية" in api.last()
    await msg(app, "12345")
    joined = "\n".join(m["text"] for m in api.sent)
    assert mb.ASK_PASSWORD not in joined, "مفيش 2FA مفيش رسالة باسورد"
    assert "دخل ✅" in api.last()
    assert "+201012345678" in store.accounts, store.accounts
    print("PASS 2: رقم سليم → كود → من غير 2FA مفيش رسالة باسورد")


async def t_add_number_2fa():
    app, api, _ = make_app(lambda: FakeClient(needs_2fa=True))
    await cb(app, "addnum")
    await msg(app, "+201012345678")
    await msg(app, "12345")
    assert api.last() == mb.ASK_PASSWORD, api.last()
    await msg(app, "mypass")
    assert "دخل ✅" in api.last()
    print("PASS 3: حساب فيه 2FA → رسالة باسورد لوحدها → بعدها جاهز")


async def t_restricted_number_known():
    store = FakeStore()
    store.set("restricted:+201012345678", {"at": time.time(), "seconds": 23 * 3600 + 59 * 60})
    app, api, _ = make_app(lambda: FakeClient(), store)
    await cb(app, "addnum")
    await msg(app, "+201012345678")
    assert "الرقم ده متقيد يا معلم" in api.last(), api.last()
    assert "23 ساعة" in api.last(), api.last()
    print("PASS 4: رقم متقيد بمدة معروفة → «متقيد يا معلم» + المدة")


async def t_restricted_number_unknown():
    store = FakeStore()
    store.set("restricted:+201012345678", {"at": time.time(), "seconds": 0})
    app, api, _ = make_app(lambda: FakeClient(), store)
    await cb(app, "addnum")
    await msg(app, "+201012345678")
    assert "الرقم ده متقيد يا معلم" in api.last()
    assert "استنى لحد ما يتفك" in api.last(), api.last()
    print("PASS 5: رقم متقيد بمدة مش معروفة → «استنى لحد ما يتفك»")


async def t_start_without_number():
    app, api, _ = make_app(lambda: FakeClient())
    await cb(app, "start")
    assert "أضف رقم" in api.last(), api.last()
    print("PASS 6: «ابدأ النقل» من غير رقم → يطلب إضافة رقم")


async def t_run_live_message():
    src = [user(1, "بلاك"), user(2, "أحمد"), user(3, "سارة", online=False), user(4, "قديم"), user(6, "محمود")]
    dest = [user(4, "قديم")]

    calls = []

    async def fake_add(client, d, u):
        calls.append(u.id)

    mb.add_member = fake_add

    client = FakeClient(members=src)
    client.dest_members = dest
    app, api, store = make_app(lambda: client)

    async def resolve(cl, ref):
        return Channel(id=1 if "src" in ref else 2, title=ref, photo=None, date=None, megagroup=True)

    mb.resolve_chat = resolve

    async def participants(cl, entity):
        return dest if entity.id == 2 else src

    mb.all_participants = participants

    app.clients[OWNER] = client
    app.save_chat(OWNER, "source", "src", "شات المصدر")
    app.save_chat(OWNER, "dest", "dst", "شات الهدف")
    app.state(OWNER).update({"step": "confirm", "phone": "+201012345678"})
    await cb(app, "go")
    await asyncio.sleep(0.2)

    progress_sends = [m for m in api.sent if "النقل شغال" in m["text"]]
    assert len(progress_sends) == 1, f"رسالة تقدم واحدة بس، لقيت {len(progress_sends)}"
    assert calls == [1, 2, 6, 3], calls
    assert all(e["id"] == progress_sends[0]["id"] for e in api.edited), "التعديل على نفس الرسالة"
    texts = [e["text"] for e in api.edited]
    assert any("تمت إضافة بلاك · 1" in t and "<blockquote>" in t for t in texts), texts[:3]
    assert any("تمت إضافة أحمد · 2" in t for t in texts)
    assert "الترتيب" in texts[-1]
    assert "خلصت" in api.edited[-1]["text"]
    print("PASS 7: رسالة واحدة بتتعدل في مكانها + الأسماء والعدّاد + التخطي")


async def t_restricted_during_run():
    src = [user(1, "بلاك"), user(2, "أحمد")]

    async def fake_add(client, d, u):
        if u.id == 2:
            raise errors.PeerFloodError(request=None)

    mb.add_member = fake_add
    client = FakeClient(members=src)
    app, api, store = make_app(lambda: client)

    async def resolve(cl, ref):
        return Channel(id=1 if "src" in ref else 2, title=ref, photo=None, date=None, megagroup=True)

    async def participants(cl, entity):
        return [] if entity.id == 2 else src

    mb.resolve_chat = resolve
    mb.all_participants = participants

    app.clients[OWNER] = client
    app.save_chat(OWNER, "source", "src", "شات المصدر")
    app.save_chat(OWNER, "dest", "dst", "شات الهدف")
    app.state(OWNER).update({"step": "confirm", "phone": "+2010999"})
    await cb(app, "go")
    await asyncio.sleep(0.2)

    last = api.edited[-1]["text"]
    assert "الرقم ده متقيد إضافة يا معلم" in last, last
    assert "تمت إضافة بلاك · 1" in last
    assert store.get("restricted:+2010999") is not None, "المفروض يتسجل إن الرقم اتقيد"
    assert any(b["callback_data"] == "newnum" for row in api.edited[-1]["markup"]["inline_keyboard"] for b in row)
    print("PASS 8: التقيد وسط النقل → رسالة التقيد + الزرار + تسجيل الرقم")


async def t_saved_chats():
    client = FakeClient()
    app, api, store = make_app(lambda: client)

    async def resolve(cl, ref):
        return Channel(id=1, title=f"اسم {ref}", photo=None, date=None, megagroup=True)

    mb.resolve_chat = resolve
    app.clients[OWNER] = client

    await cb(app, "setsrc")
    assert "لينك الشات" in api.last(), api.last()
    await msg(app, "https://t.me/srcgroup")
    assert "اتحفظت" in api.last() and "اسم https://t.me/srcgroup" in api.last(), api.last()
    assert "📥 الشات اللي هناخد منه: <b>اسم https://t.me/srcgroup</b>" in api.last()

    await cb(app, "setdst")
    assert "لينك الشات" in api.last(), api.last()
    await msg(app, "https://t.me/dstgroup")
    assert "📤 الشات اللي هننقل له: <b>اسم https://t.me/dstgroup</b>" in api.last(), api.last()

    await cb(app, "start")
    confirm = api.last()
    assert "تأكيد النقل" in confirm and "اسم https://t.me/srcgroup" in confirm and "اسم https://t.me/dstgroup" in confirm, confirm

    await msg(app, "/start")
    menu = api.last()
    assert "📥 الشات اللي هناخد منه: <b>اسم https://t.me/srcgroup</b>" in menu
    assert "📤 الشات اللي هننقل له: <b>اسم https://t.me/dstgroup</b>" in menu
    print("PASS 10: القناتين بيتحفظوا ويظهروا في المنيو، و«ابدأ النقل» بيأكد بس")


async def t_swap_number():
    app, api, store = make_app(lambda: FakeClient())
    store.save_account("+201000000001", "sess-old", 1, "h")
    store.set("active_phone", "+201000000001")
    store.set("account_name", "القديم")
    app.save_chat(OWNER, "source", "src", "شات المصدر")
    app.save_chat(OWNER, "dest", "dst", "شات الهدف")
    store.set("job", {"source": "src", "dest": "dst", "added": 12, "processed": [1, 2], "status": "restricted"})
    app.clients[OWNER] = FakeClient()

    await cb(app, "addnum")
    assert "تغيير الرقم" in str(api.sent[-1]["markup"]), api.last()
    await cb(app, "swapnum")
    assert "الرقم الجديد" in api.last()
    await msg(app, "+201000000002")
    await msg(app, "12345")
    last = api.last()
    assert "الرقم اتغير" in last, last
    assert "12" in last and "الشاتين محفوظين" in last, last
    assert "+201000000001" not in store.accounts, store.accounts
    assert "+201000000002" in store.accounts, store.accounts
    assert store.get("active_phone") == "+201000000002"
    assert app.saved_chat(OWNER, "source")["ref"] == "src"
    assert app.saved_chat(OWNER, "dest")["ref"] == "dst"
    assert store.get("job")["added"] == 12
    print("PASS 11: تغيير الرقم — القديم اتمسح، الشاتين والنقل فضلوا زي ما هما")


async def t_multi_pending():
    made = []

    def factory():
        c = FakeClient()
        made.append(c)
        return c

    app, api, store = make_app(factory)
    await cb(app, "addnum")
    await msg(app, "+201000000001")
    assert "أرقام مستنية" in api.last() and "+201000000001" in api.last(), api.last()

    await msg(app, "+201000000002")
    assert "+201000000001" in api.last() and "+201000000002" in api.last(), api.last()
    assert len(app.pendings(OWNER)) == 2, app.pendings(OWNER)

    await msg(app, "99999")   # كود مش مطابق لأي رقم
    assert "مش مطابق" in api.last(), api.last()
    assert str(api.sent[-1]["markup"]).count("pick:") == 2

    await cb(app, "pick:1")
    await msg(app, "12345")
    assert len(app.pendings(OWNER)) == 1, app.pendings(OWNER)
    assert app.pendings(OWNER)[0].phone == "+201000000001"
    assert store.account("+201000000002") is not None
    assert "فاضل أرقام تانية" in api.last(), api.last()

    await cb(app, "rs:0")
    assert "اتبعت على" in api.last() and "SMS" in api.last(), api.last()

    await cb(app, "dr:0")
    assert len(app.pendings(OWNER)) == 0
    assert "مسحت الرقم" in api.last()
    print("PASS 13: أكتر من رقم مستني — قائمة، اختيار، إعادة إرسال كود، ومسح رقم")


async def t_paste_and_match():
    codes = iter(["11111", "22222", "33333", "44444", "55555"])

    def factory():
        return FakeClient(expected_code=next(codes))

    app, api, store = make_app(factory)
    await cb(app, "addnum")
    paste = "+201012345678\n+447700900123\n+12025550123\n+4915112345678\n+33612345678"
    await msg(app, paste)
    assert len(app.pendings(OWNER)) == 5, app.pendings(OWNER)
    assert "بعتّ كود لـ <b>5</b> رقم" in api.last(), api.last()
    phones = [p.phone for p in app.pendings(OWNER)]
    assert phones == ["+201012345678", "+447700900123", "+12025550123", "+4915112345678", "+33612345678"], phones

    await msg(app, "33333")   # كود الرقم التالت
    assert len(app.pendings(OWNER)) == 4, app.pendings(OWNER)
    assert store.account("+12025550123") is not None, store.accounts
    assert "+12025550123" not in [p.phone for p in app.pendings(OWNER)]
    print("PASS 14: لصق 5 أرقام من دول مختلفة + كود واحد عرف صاحبه لوحده")


async def t_bulk_codes():
    codes = iter(["11111", "22222", "33333"])

    def factory():
        return FakeClient(expected_code=next(codes))

    app, api, store = make_app(factory)
    await cb(app, "addnum")
    await msg(app, "+201012345678\n+447700900123\n+12025550123")
    assert len(app.pendings(OWNER)) == 3, app.pendings(OWNER)

    await msg(app, "99999\n33333\n11111")
    last = api.last()
    assert "اتفتح <b>2</b> رقم" in last, last
    assert "+201012345678" in last and "+12025550123" in last, last
    assert "1 كود اترفض" in last, last
    assert len(app.pendings(OWNER)) == 1, app.pendings(OWNER)
    assert store.account("+447700900123") is None

    await msg(app, "88888\n77777")
    assert "الأكواد كلها غلط، مفيش ولا رقم فتح" in api.last(), api.last()
    print("PASS 15: لصقة أكواد — اتنين فتحوا، واحد اترفض، وملخص واضح؛ وكلها غلط ليها رسالة")


async def t_live_chat_sequence():
    """نفس اللي حصل لايف: دوس الشات، دوس تغيير، ابعت اللينك."""
    async def resolve(cl, ref):
        return Channel(id=1, title=f"اسم {ref}", photo=None, date=None, megagroup=True)

    mb.resolve_chat = resolve
    app, api, store = make_app(lambda: FakeClient())
    app.clients[OWNER] = FakeClient()

    await cb(app, "setsrc")                      # مفيش محفوظ → يسأل على اللينك
    assert "لينك الشات" in api.last(), api.last()
    await msg(app, "https://t.me/mychat")
    assert "اتحفظت" in api.last() and "mychat" in api.last(), api.last()

    await cb(app, "setsrc")                      # محفوظ → يعرض الحالي + تغيير
    assert "الحالي" in api.last(), api.last()
    btn = [b for row in api.sent[-1]["markup"]["inline_keyboard"] for b in row
           if b["callback_data"].startswith("edit:")][0]
    await cb(app, btn["callback_data"])          # الزرار الحقيقي من الكيبورد
    assert "لينك الشات" in api.last(), api.last()
    await msg(app, "https://t.me/otherchat")
    assert "otherchat" in api.last(), api.last()
    assert app.saved_chat(OWNER, "source")["ref"] == "https://t.me/otherchat"
    print("PASS 19: سيناريو الشات لايف — عرض، تغيير، وحفظ اللينك الجديد")


async def t_every_button():
    """كل زرار في كل كيبورد لازم يعمل حاجة — مفيش زرار ميت."""
    boards = [mb.MAIN_KB, mb.CONFIRM_KB, mb.RUN_KB, mb.NEW_NUMBER_KB, mb.RETRY_KB,
              mb.ASK_PHONE_KB, mb.RESUME_KB, mb.chat_kb("source"), mb.chat_kb("dest")]
    datas = set()
    for b in boards:
        for row in b["inline_keyboard"]:
            for btn in row:
                datas.add(btn["callback_data"])
    dead = []
    for d in sorted(datas):
        app, api, store = make_app(lambda: FakeClient())
        app.clients[OWNER] = FakeClient()
        before = api.sent_count
        await cb(app, d)
        if api.sent_count == before:
            dead.append(d)
    assert not dead, f"زرار ميت: {dead}"
    print(f"PASS 20: كل الأزرار ({len(datas)}) بتعمل حاجة — مفيش زرار ميت")


async def t_code_in_text():
    """كود جاي من واتساب أو منسوخ مع كلام حواليه."""
    app, api, store = make_app(lambda: FakeClient())
    await cb(app, "addnum")
    await msg(app, "+201000000001")
    await msg(app, "كود تيليجرام بتاعك: 12345 (صالح 5 دقايق)")
    assert len(app.pendings(OWNER)) == 0, app.pendings(OWNER)
    assert store.account("+201000000001") is not None
    print("PASS 18: كود جوه كلام (زي رسالة واتساب) اتقري صح")


async def t_routes():
    made = []

    def factory():
        c = FakeClient()
        made.append(c)
        return c

    app, api, store = make_app(factory)
    await cb(app, "addnum")
    await msg(app, "+201000000001")
    item = app.pendings(OWNER)[0]
    assert item.route == "app", item.route
    assert "كود في التطبيق" in api.last(), api.last()

    await cb(app, "rs:0")
    assert "SMS" in api.last(), api.last()
    assert app.pendings(OWNER)[0].route == "sms"

    await cb(app, "miss:0")
    assert "موصلش" in api.last(), api.last()
    assert "· رسالة SMS" in api.last(), api.last()
    print("PASS 17: الطريق بتاع كل رقم ظاهر، إعادة الإرسال بتحدّثه، و«الكود موصلش» بيبلّغ تيليجرام")


async def t_live_paste():
    """اللصقة الحقيقية اللي بعتها من المنيو من غير ما يدوس أضف رقم."""
    def factory():
        return FakeClient(expected_code="12345")

    app, api, store = make_app(factory)
    await msg(app, "/start")
    paste = ("+22383769355\n+22392608584\n+22376751481\n+22373117391\n+22372074866\n"
             "+22375011882\n+22393671708\n+22390131708\n+22382121330\n+22375666891")
    await msg(app, paste)
    assert len(app.pendings(OWNER)) == 10, len(app.pendings(OWNER))
    assert "بعتّ كود لـ <b>10</b> رقم" in api.last(), api.last()
    assert "+22383769355" in api.last()
    print("PASS 16: اللصقة الحقيقية (10 أرقام) من المنيو طلبت كود لكل واحد")


async def t_silent_refusal():
    """تيليجرام بيرد ok لكن بيرفض العضو بصمت (missing_invitees)."""
    src = [user(1, "أ"), user(2, "ب"), user(3, "ج")]

    async def fake_add(client, d, u):
        if u.id == 1:
            return "premium_would_allow_invite"
        if u.id == 3:
            return "missing_invitees"
        return None

    mb.add_member = fake_add
    client = FakeClient(members=src)
    app, api, store = make_app(lambda: client)
    dest_calls = {"n": 0}
    dest_before = []
    dest_after = [user(2, "ب")]

    async def resolve(cl, ref):
        return Channel(id=1 if "src" in ref else 2, title=ref, photo=None, date=None, megagroup=True)

    async def participants(cl, entity):
        if entity.id == 2:
            dest_calls["n"] += 1
            return dest_before if dest_calls["n"] == 1 else dest_after
        return src

    mb.resolve_chat = resolve
    mb.all_participants = participants
    app.clients[OWNER] = client
    app.save_chat(OWNER, "source", "src", "شات")
    app.save_chat(OWNER, "dest", "dst", "شات")
    app.state(OWNER).update({"step": "confirm", "phone": "+2010999"})
    await cb(app, "go")
    await asyncio.sleep(0.4)

    final = api.edited[-1]["text"]
    assert "ضفت <b>1</b>" in final, final
    assert "وصلوا فعلاً <b>1</b>" in final, final
    assert "محتاج حساب بريميم" not in final
    assert "محتاج حساب بريميوم 1" in final, final
    assert "تيليجرام رفضه بصمت 1" in final, final
    print("PASS 23: الرفض الصامت بيتحسب رفض مش إضافة، والعدّاد النهائي بيأكد اللي وصل فعلاً")


async def t_ranking():
    """الترتيب: أونلاين ← آخر ساعة ← آخر 90 يوم ← قديم ← مخفي، وفئة كاملة قبل اللي بعدها."""
    now = datetime.now(timezone.utc)
    people = [
        User(id=1, first_name="مخفي", status=None),
        User(id=2, first_name="قديم", status=UserStatusOffline(was_online=now - timedelta(days=200))),
        User(id=3, first_name="آخر 90 يوم", status=UserStatusOffline(was_online=now - timedelta(days=40))),
        User(id=4, first_name="حديث", status=UserStatusRecently()),
        User(id=5, first_name="آخر ساعة", status=UserStatusOffline(was_online=now - timedelta(minutes=20))),
        User(id=6, first_name="أونلاين", status=UserStatusOnline(expires=None)),
        User(id=7, first_name="أونلاين 2", status=UserStatusOnline(expires=None)),
    ]
    order = []

    async def fake_add(client, d, u):
        order.append(u.id)

    mb.add_member = fake_add
    client = FakeClient(members=people)
    app, api, store = make_app(lambda: client)

    async def resolve(cl, ref):
        return Channel(id=1 if "src" in ref else 2, title=ref, photo=None, date=None, megagroup=True)

    async def participants(cl, entity):
        return [] if entity.id == 2 else people

    mb.resolve_chat = resolve
    mb.all_participants = participants
    app.clients[OWNER] = client
    app.save_chat(OWNER, "source", "src", "شات")
    app.save_chat(OWNER, "dest", "dst", "شات")
    app.state(OWNER).update({"step": "confirm", "phone": "+2010888"})
    await cb(app, "go")
    await asyncio.sleep(0.4)

    # الاتنين أونلاين الأول، وبعدين آخر ساعة، وبعدين آخر 90 يوم، وبعدين قديم، وبعدين مخفي
    assert order == [6, 7, 5, 3, 4, 2, 1], order
    texts = [e["text"] for e in api.edited]
    assert any("— أونلاين (2) —" in t for t in texts), texts
    assert any("— آخر ساعة (1) —" in t for t in texts), texts
    last = texts[-1]
    for label, count in (("أونلاين", 2), ("آخر ساعة", 1), ("آخر 90 يوم", 2), ("قديم", 1), ("مخفي", 1)):
        assert f"{label} {count}" in last, (label, last)
    print("PASS 22: الترتيب أونلاين ← آخر ساعة ← آخر 90 يوم ← قديم ← مخفي، وكل فئة بتخلص قبل اللي بعدها")


async def t_reasons():
    """أسباب الفشل بتتعدّ وتتعرض، وChatWriteForbidden بيوقف النقل زي PeerFlood."""
    src = [user(1, "أ"), user(2, "ب"), user(3, "ج")]

    async def fake_add(client, d, u):
        if u.id == 1:
            raise errors.UserPrivacyRestrictedError(request=None)
        if u.id == 2:
            raise errors.UserNotMutualContactError(request=None)
        raise errors.ChatWriteForbiddenError(request=None)

    mb.add_member = fake_add
    client = FakeClient(members=src)
    app, api, store = make_app(lambda: client)

    async def resolve(cl, ref):
        return Channel(id=1 if "src" in ref else 2, title=ref, photo=None, date=None, megagroup=True)

    async def participants(cl, entity):
        return [] if entity.id == 2 else src

    mb.resolve_chat = resolve
    mb.all_participants = participants
    app.clients[OWNER] = client
    app.save_chat(OWNER, "source", "src", "شات المصدر")
    app.save_chat(OWNER, "dest", "dst", "شات الهدف")
    app.state(OWNER).update({"step": "confirm", "phone": "+2010555"})
    await cb(app, "go")
    await asyncio.sleep(0.3)

    last = api.edited[-1]["text"]
    assert "الرقم ده متقيد إضافة يا معلم" in last, last
    assert "خصوصية مقفولة 1" in last, last
    assert "مش جهة اتصال 1" in last, last
    assert store.get("restricted:+2010555") is not None

    # والملخص العادي (من غير تقيد) بيعرض الأسباب
    src2 = [user(5, "س"), user(6, "ص")]

    async def fake_add2(client, d, u):
        raise errors.UserPrivacyRestrictedError(request=None)

    mb.add_member = fake_add2
    client2 = FakeClient(members=src2)

    async def participants2(cl, entity):
        return [] if entity.id == 2 else src2

    mb.all_participants = participants2
    app2, api2, store2 = make_app(lambda: client2)
    app2.clients[OWNER] = client2
    app2.save_chat(OWNER, "source", "src", "شات")
    app2.save_chat(OWNER, "dest", "dst", "شات")
    app2.state(OWNER).update({"step": "confirm", "phone": "+2010777"})
    await cb(app2, "go")
    await asyncio.sleep(0.3)
    final = api2.edited[-1]["text"]
    assert "خلصت" in final and "فشل 2" in final and "خصوصية مقفولة 2" in final, final
    print("PASS 21: أسباب الفشل معدودة ومعروضة، وChatWriteForbidden بيوقف ويطلب رقم جديد")


async def t_stale_callback():
    """دوسة قديمة: تيليجرام بيرفض answerCallbackQuery، بس الفعل لازم يتنفّذ."""
    app, api, store = make_app(lambda: FakeClient())
    api.answer_ok = False
    await cb(app, "stop")
    assert "مفيش نقل شغال" in api.last(), api.last()

    api.answer_ok = False
    await cb(app, "dev")
    assert "@Mr_ll7ll" in api.last(), api.last()

    app2, api2, _ = make_app(lambda: FakeClient())
    api2.answer_ok = False
    await cb(app2, "menu")
    assert "ناقل الأعضاء" in api2.last(), api2.last()
    print("PASS 12: دوسة قديمة/مرفوضة — الفعل اتنفّذ ورد برسالة عادية")


async def t_dev_and_channel():
    app, api, _ = make_app(lambda: FakeClient())
    await cb(app, "dev")
    assert "@Mr_ll7ll" in api.last()
    await cb(app, "channel")
    assert "t.me/updates" in api.last()
    print("PASS 9: أزرار المطور وقناة التحديثات")


async def t_restricted_guard():
    """رقم لسه متقيد: «ابدأ» مش بيحاول يضيف خالص، بيقول متقيد ويقف."""
    src = [user(1, "أ"), user(2, "ب")]
    added = []

    async def fake_add(client, d, u):
        added.append(u.id)

    mb.add_member = fake_add
    client = FakeClient(members=src)
    app, api, store = make_app(lambda: client)

    async def resolve(cl, ref):
        return Channel(id=1 if "src" in ref else 2, title=ref, photo=None, date=None, megagroup=True)

    async def participants(cl, entity):
        return [] if entity.id == 2 else src

    mb.resolve_chat = resolve
    mb.all_participants = participants
    app.clients[OWNER] = client
    app.save_chat(OWNER, "source", "src", "شات")
    app.save_chat(OWNER, "dest", "dst", "شات")
    app.state(OWNER).update({"step": "confirm", "phone": "+2010999"})
    app.mark_restricted("+2010999", 3600)

    await cb(app, "go")
    await asyncio.sleep(0.3)

    assert added == [], added
    last = api.sent[-1]["text"]
    assert "متقيد" in last and "مش هحاول أضيف" in last, last
    assert app.state(OWNER)["step"] == "restricted", app.state(OWNER)
    print("PASS 24: رقم متقيد → مفيش أي محاولة إضافة، رسالة تقيد وبس")


async def main():
    await t_menu()
    await t_add_number_ok_no_2fa()
    await t_add_number_2fa()
    await t_restricted_number_known()
    await t_restricted_number_unknown()
    await t_start_without_number()
    await t_run_live_message()
    await t_restricted_during_run()
    await t_saved_chats()
    await t_swap_number()
    await t_multi_pending()
    await t_paste_and_match()
    await t_bulk_codes()
    await t_live_paste()
    await t_live_chat_sequence()
    await t_every_button()
    await t_code_in_text()
    await t_routes()
    await t_silent_refusal()
    await t_ranking()
    await t_restricted_guard()
    await t_reasons()
    await t_stale_callback()
    await t_dev_and_channel()
    print("\nكل الاختبارات عدّت ✅")


if __name__ == "__main__":
    asyncio.run(main())
