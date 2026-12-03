"""Запуск «Голоса горожанина» одной командой: python run.py

Ставит недостающие зависимости, при первом запуске создаёт backend/.env для демо,
поднимает сайт и API на одном адресе и открывает браузер.

    python run.py                 обычный запуск, порт 8000
    python run.py --port 8010     другой порт
    python run.py --no-browser    не открывать браузер
    python run.py --host 0.0.0.0  открыть сайт телефонам и ноутбукам в той же сети
"""
import argparse
import os
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

BACKEND = Path(__file__).resolve().parent / "backend"
MODULES = ("fastapi", "uvicorn", "sqlalchemy", "pydantic_settings", "jose")


def missing_modules() -> list[str]:
    from importlib.util import find_spec

    return [name for name in MODULES if find_spec(name) is None]


def install_dependencies() -> None:
    if not missing_modules():
        return
    print("Устанавливаю зависимости (нужен интернет, только в первый раз)...")
    result = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(BACKEND / "requirements.txt")])
    if result.returncode:
        sys.exit("Не удалось установить зависимости. Проверьте интернет и повторите запуск.")
    import importlib

    importlib.invalidate_caches()


def create_env() -> None:
    env = BACKEND / ".env"
    if env.exists():
        return
    lines = (BACKEND / ".env.example").read_text(encoding="utf-8").splitlines()
    lines = ["DATABASE_URL=sqlite:///./demo.db" if line.startswith("DATABASE_URL=") else line for line in lines]
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Создан backend/.env с настройками демо.")


def port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Запуск сайта и API")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 — открыть сайт для других устройств в локальной сети")
    args = parser.parse_args()

    if sys.version_info < (3, 11):
        sys.exit("Нужен Python 3.11 или новее.")
    if not port_is_free(args.port):
        sys.exit(f"Порт {args.port} занят: возможно, сайт уже запущен. "
                 f"Закройте то окно (Ctrl+C) или выполните: python run.py --port {args.port + 10}")
    install_dependencies()
    create_env()

    # настройки и путь к базе задаются относительно папки backend
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    import uvicorn

    url = f"http://127.0.0.1:{args.port}/"
    print(f"\nСайт:      {url}\nМодерация: {url}moderation.html\nAPI:       {url}docs\nОстановить: Ctrl+C\n", flush=True)
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run("app.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
