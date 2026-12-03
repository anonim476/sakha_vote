from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./sakha_vote.db"
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    support_threshold: int = 3
    # Сколько дней нельзя менять округ после выбора (0 — без ограничения). Модераторов это не касается.
    district_lock_days: int = 30
    # Сколько минут автор может править идею до того, как её увидит модератор (0 — окна нет).
    edit_window_minutes: int = 30
    # Защита очереди модерации от спама: новых идей в сутки и одновременно «на проверке» от одного жителя.
    max_ideas_per_day: int = 10
    max_ideas_pending: int = 3
    max_photos: int = 5
    # Куда сохранять загруженные фото и их предельный размер.
    upload_dir: str = "uploads"
    max_upload_mb: int = 5
    debug: bool = True
    admin_phones: str = ""
    demo_code: str = "1234"
    # Если задан, модераторы и администраторы входят только по этому коду.
    staff_code: str = ""
    # Демо-инициативы и опрос в пустой базе (только при DEBUG=true).
    demo_data: bool = True
    # Машинный перевод идей (Яндекс Переводчик, Yandex Cloud). Без ключа перевод выключен и тексты никуда не уходят.
    yandex_cloud_api_key: str = ""
    yandex_cloud_folder: str = ""
    yandex_translate_url: str = "https://translate.api.cloud.yandex.net/translate/v2/translate"
    # Уведомления на телефон (Web Push): ключ сервера VAPID (32 байта, base64url) и контакт для служб уведомлений.
    # Без ключа уведомления выключены; deploy/install.sh создаёт ключ сам.
    vapid_private_key: str = ""
    vapid_subject: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if not settings.debug and settings.jwt_secret == "change-me-in-production":
        raise RuntimeError("Set JWT_SECRET before running with DEBUG=false")
    return settings
