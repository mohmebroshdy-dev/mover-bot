#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تشفير حالة البوت بين دورات GitHub Actions.

بيستخدم SecretBox من libsodium (XSalsa20-Poly1305) — تشفير موثّق:
أي تعديل بايت واحد في الملف بيخلي الفك يرفض، مش بيفك نص مغلوط.

    python3 scripts/state_crypt.py save      → state.enc
    python3 scripts/state_crypt.py restore   → data/moverbot.sqlite3
"""

from __future__ import annotations

import hashlib
import io
import os
import sqlite3
import sys
import tarfile

from nacl import secret
from nacl.exceptions import CryptoError

STATE_KEY_MIN = 24  # حروف على الأقل


def _key() -> bytes:
    raw = os.environ.get("STATE_KEY", "")
    if len(raw) < STATE_KEY_MIN:
        raise SystemExit(f"STATE_KEY لازم يكون {STATE_KEY_MIN} حرف على الأقل")
    # مفتاح 32 بايت من أي كلمة سر طويلة
    return hashlib.sha256(raw.encode("utf-8")).digest()


def save() -> None:
    box = secret.SecretBox(_key())
    payload = b""
    if os.path.exists("data/moverbot.sqlite3"):
        os.makedirs("out", exist_ok=True)
        src = sqlite3.connect("data/moverbot.sqlite3")
        dst = sqlite3.connect("out/state.db")
        with dst:
            src.backup(dst)
        dst.close()
        src.close()
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            tar.add("out/state.db", arcname="state.db")
        payload = buf.getvalue()
    else:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            pass
        payload = buf.getvalue()

    blob = bytes(box.encrypt(payload))  # nonce عشوائي + ciphertext + MAC
    with open("state.enc", "wb") as fh:
        fh.write(blob)
    print(f"state saved: {len(blob)} bytes (encrypted)")


def restore() -> None:
    if not os.path.exists("restore/state.enc"):
        print("no previous state — starting fresh")
        return
    box = secret.SecretBox(_key())
    with open("restore/state.enc", "rb") as fh:
        blob = fh.read()
    try:
        plain = box.decrypt(blob)
    except CryptoError:
        raise SystemExit("state.enc مش بيفك — المفتاح غلط أو الملف اتعدّل")
    os.makedirs("data", exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(plain), mode="r:gz") as tar:
        tar.extractall("data")
    if os.path.exists("data/state.db"):
        for stale in ("data/moverbot.sqlite3-wal", "data/moverbot.sqlite3-shm"):
            if os.path.exists(stale):
                os.remove(stale)
        os.replace("data/state.db", "data/moverbot.sqlite3")
    print("state restored")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "save":
        save()
    elif action == "restore":
        restore()
    else:
        raise SystemExit("usage: state_crypt.py save|restore")
