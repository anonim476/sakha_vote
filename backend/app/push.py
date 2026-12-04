"""Уведомления на телефон (Web Push): шифрование сообщения (RFC 8291, aes128gcm) и подпись сервера VAPID (RFC 8292).

Без сторонних библиотек отправки: нужна только cryptography (уже ставится с python-jose).
Ключ сервера — VAPID_PRIVATE_KEY (32 байта в base64url) в /etc/golos.env; без ключа уведомления выключены.
Отправка идёт после сохранения в базу, в отдельном потоке: ответ сайту не ждёт сервер push-уведомлений.
"""
import base64
import json
import logging
import os
import struct
import threading
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import get_settings

logger = logging.getLogger("uvicorn.error")


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _private_key():
    raw = get_settings().vapid_private_key
    if not raw:
        return None
    return ec.derive_private_key(int.from_bytes(unb64u(raw), "big"), ec.SECP256R1())


def _point(public_key) -> bytes:
    return public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# подписки принимаем только от служб уведомлений браузеров: сервер сам ходит по адресу подписки
# Chrome отдаёт адреса вида https://jmt17.google.com/fcm/send/…, Firefox — updates.push.services.mozilla.com,
# Safari — web.push.apple.com, Edge — *.notify.windows.com
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "google.com", "updates.push.services.mozilla.com",
              "push.services.mozilla.com", "push.apple.com", "notify.windows.com")


def allowed_endpoint(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and parts.port in (None, 443) and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def enabled() -> bool:
    return _private_key() is not None


def public_key() -> str | None:
    key = _private_key()
    return b64u(_point(key.public_key())) if key else None


def new_private_key() -> str:
    """Новый ключ сервера: python -c 'from app.push import new_private_key; print(new_private_key())'."""
    key = ec.generate_private_key(ec.SECP256R1())
    return b64u(key.private_numbers().private_value.to_bytes(32, "big"))


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes | None = None, server_key=None) -> bytes:
    """Тело запроса aes128gcm: salt(16) | rs(4) | idlen(1) | ключ сервера(65) | шифротекст."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_public = _point(server_key.public_key())
    shared = server_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    cipher = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)  # \x02 — последняя (единственная) запись
    return salt + struct.pack(">I", 4096) + bytes([len(as_public)]) + as_public + cipher


def vapid_header(endpoint: str) -> str:
    key = _private_key()
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600,
              "sub": get_settings().vapid_subject or "https://github.com/anonim476/sakha_vote"}
    signing = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()) + "." + \
        b64u(json.dumps(claims, separators=(",", ":")).encode())
    r, s = decode_dss_signature(key.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    token = signing + "." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={token}, k={public_key()}"


def send(endpoint: str, p256dh: str, auth: str, message: dict, ttl: int = 86400) -> int:
    """Отправить одно уведомление; возвращает HTTP-код сервиса (201 — принято, 404/410 — подписки больше нет)."""
    if not allowed_endpoint(endpoint):
        return 410
    body = encrypt(json.dumps(message, ensure_ascii=False).encode(), p256dh, auth)
    headers = {"Authorization": vapid_header(endpoint), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
               "TTL": str(ttl), "Urgency": "normal"}
    return httpx.post(endpoint, content=body, headers=headers, timeout=10).status_code


# — тексты: событие идеи → заголовок и строка уведомления на языке подписки —
TITLE = {"ru": "Голос Горожанина", "sah": "Куорат олохтооҕун куолаһа"}
TEXT = {
    "approved": ("Идея прошла проверку и собирает поддержку", "Идея бэрэбиэркэни ааста уонна өйөбүл хомуйар"),
    "rejected": ("Идея отклонена модератором", "Идеяны модератор ылымна"),
    "revision": ("Идея возвращена вам на доработку", "Идея эһиэхэ көннөрөргө төннөрүлүннэ"),
    "support_reached": ("Идея набрала поддержку соседей", "Идея ыаллыы олорооччулар өйөбүллэрин хомуйда"),
    "voting_started": ("Открыто голосование по вашей идее", "Эһиги идеяҕытыгар куоластааһын аһылынна"),
    "voting_closed": ("Голосование по вашей идее завершено", "Эһиги идеяҕытыгар куоластааһын бүттэ"),
    "in_progress": ("Идея взята в работу", "Идея үлэҕэ ылылынна"),
    "progress_updated": ("Обновлён ход работ по идее", "Идеянан үлэ хаамыыта саҥардылынна"),
    "completed": ("Идея реализована", "Идея олоххо киирдэ"),
    "deletion_declined": ("В удалении идеи отказано", "Идеяны сотуу көҥүллэммэтэ"),
    "deleted": ("Идея удалена по вашему запросу", "Идея эһиги көрдөһүүгүтүнэн сотулунна"),
    "removed": ("Идея удалена модератором", "Идеяны модератор сотто"),
}


def message_for(kind: str, idea_id: int, title: str, lang: str) -> dict:
    ru, sah = TEXT.get(kind, ("Новое по вашей идее", "Эһиги идеяҕытыгар саҥа"))
    lang = "sah" if lang == "sah" else "ru"
    return {"title": TITLE[lang], "body": f"{sah if lang == 'sah' else ru}: «{title}»", "url": f"/#/idea/{idea_id}", "tag": f"idea-{idea_id}"}


# — очередь отправки: события копятся в сессии и уходят после успешного commit —
def queue(db, idea_id: int, kind: str, actor_id: int | None) -> None:
    db.info.setdefault("push", []).append((idea_id, kind, actor_id))


def run_async(job) -> None:
    threading.Thread(target=job, daemon=True).start()


def deliver(events: list) -> None:
    """Разослать уведомления авторам идей; подписки, которых больше нет (404/410), удаляются."""
    from .database import SessionLocal
    from .models import Initiative, PushSubscription

    with SessionLocal() as db:
        for idea_id, kind, actor_id in events:
            idea = db.get(Initiative, idea_id)
            if not idea or idea.author_id == actor_id:
                continue
            for sub in db.query(PushSubscription).filter(PushSubscription.user_id == idea.author_id).all():
                try:
                    code = send(sub.endpoint, sub.p256dh, sub.auth, message_for(kind, idea.id, idea.title, sub.lang))
                except Exception as exc:  # сеть, неверный ключ подписки — пропускаем, остальные отправляем
                    logger.warning("Push failed: %s", exc.__class__.__name__)
                    continue
                if code in (404, 410):
                    db.delete(sub)
                elif code >= 400:
                    logger.warning("Push service answered %s", code)
        db.commit()


def _after_commit(session) -> None:
    events = session.info.pop("push", None)
    if events and enabled():
        run_async(lambda: deliver(events))


def _after_rollback(session) -> None:
    session.info.pop("push", None)


def install_listeners() -> None:
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    if not event.contains(Session, "after_commit", _after_commit):
        event.listen(Session, "after_commit", _after_commit)
        event.listen(Session, "after_rollback", _after_rollback)


install_listeners()
