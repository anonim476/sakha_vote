"""Загрузка фото с устройства: тело запроса — сами байты картинки (без multipart)."""
from pathlib import Path
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request

from ..config import get_settings
from ..deps import get_current_user
from ..models import User

router = APIRouter(prefix="/api", tags=["uploads"])


def upload_dir() -> Path:
    path = Path(get_settings().upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def kind(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def strip_jpeg_metadata(data: bytes) -> bytes:
    """Убрать из JPEG блоки APP1–APP15 (EXIF с координатами съёмки, XMP и т. п.)."""
    out, i = bytearray(data[:2]), 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker == 0xDA:  # дальше само изображение
            out += data[i:]
            return bytes(out)
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if not 0xE1 <= marker <= 0xEF:
            out += data[i:i + 2 + length]
        i += 2 + length
    return data


@router.post("/uploads", status_code=201)
async def upload_photo(request: Request, user: User = Depends(get_current_user)):
    limit = get_settings().max_upload_mb * 1024 * 1024
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail="Photo is too large")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(status_code=413, detail="Photo is too large")
    ext = kind(bytes(data))
    if not ext:
        raise HTTPException(status_code=415, detail="Only JPEG, PNG or WebP photos are accepted")
    if ext == "jpg":
        data = strip_jpeg_metadata(bytes(data))
    name = f"{secrets.token_hex(16)}.{ext}"
    (upload_dir() / name).write_bytes(data)
    return {"url": f"/uploads/{name}"}
