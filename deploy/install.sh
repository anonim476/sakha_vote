#!/usr/bin/env bash
# Установка «Голоса Горожанина» на чистый сервер Debian или Ubuntu.
# Запускать от root из распакованной папки проекта:  bash deploy/install.sh
# Повторный запуск обновляет код и сохраняет базу данных и настройки.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP=/srv/golos
DATA=/var/lib/golos
ENV_FILE=/etc/golos.env
ADMIN_PHONES="${ADMIN_PHONES:-+79990000000}"

[ "$(id -u)" -eq 0 ] || { echo "Запустите от root." >&2; exit 1; }
command -v apt-get >/dev/null || { echo "Нужен Debian или Ubuntu." >&2; exit 1; }

echo "== Пакеты"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip nginx ufw fail2ban curl openssl

echo "== Код"
id golos >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin golos
mkdir -p "$APP" "$DATA"
rm -rf "$APP/backend" "$APP/frontend"
cp -r "$SRC/backend" "$SRC/frontend" "$APP/"
find "$APP" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
rm -f "$APP/backend/.env" "$APP"/backend/*.db  # настройки хранятся в /etc/golos.env, база — в /var/lib/golos
python3 "$SRC/deploy/build_static.py" "$APP/frontend"  # один файл скриптов на страницу: меньше запросов

echo "== Python-окружение"
python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install --quiet --upgrade pip
"$APP/venv/bin/pip" install --quiet -r "$APP/backend/requirements.txt"

echo "== Настройки"
if [ ! -f "$ENV_FILE" ]; then
  umask 077
  cat > "$ENV_FILE" <<EOF
DATABASE_URL=sqlite:////var/lib/golos/demo.db
JWT_SECRET=$(openssl rand -hex 32)
# демо-режим: SMS и Госуслуги имитируются, код входа жителя — 1234
DEBUG=true
DEMO_DATA=true
DEMO_CODE=1234
ADMIN_PHONES=${ADMIN_PHONES}
# модераторы и администраторы входят только по этому коду
STAFF_CODE=$(python3 -c 'import secrets; print(f"{secrets.randbelow(10**4):04d}")')
SUPPORT_THRESHOLD=3
DISTRICT_LOCK_DAYS=30
EDIT_WINDOW_MINUTES=30
UPLOAD_DIR=/var/lib/golos/uploads
EOF
  umask 022
fi
# на экране входа 4 ячейки: служебный код должен быть из 4 цифр (старые установки создавали 6)
if ! grep -Eq '^STAFF_CODE=[0-9]{4}$' "$ENV_FILE"; then
  NEW_CODE=$(python3 -c 'import secrets; print(f"{secrets.randbelow(10**4):04d}")')
  sed -i "s/^STAFF_CODE=.*/STAFF_CODE=${NEW_CODE}/" "$ENV_FILE"
fi
grep -q '^UPLOAD_DIR=' "$ENV_FILE" || echo 'UPLOAD_DIR=/var/lib/golos/uploads' >> "$ENV_FILE"
mkdir -p "$DATA/uploads"
chown -R golos:golos "$DATA"
chmod -R a+rX "$APP"

echo "== Служба"
cat > /etc/systemd/system/golos.service <<'EOF'
[Unit]
Description=Golos Gorozhanina (FastAPI)
After=network.target

[Service]
User=golos
Group=golos
WorkingDirectory=/srv/golos/backend
EnvironmentFile=/etc/golos.env
ExecStart=/srv/golos/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1 --timeout-keep-alive 75
UMask=0077
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=/var/lib/golos

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable golos >/dev/null
systemctl restart golos
for _ in $(seq 1 30); do
  curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS http://127.0.0.1:8000/health >/dev/null || { echo "Приложение не запустилось: journalctl -u golos -n 50" >&2; exit 1; }

echo "== nginx"
cp "$SRC/deploy/nginx-golos.conf" /etc/nginx/conf.d/golos.conf
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl enable nginx >/dev/null
systemctl restart nginx

echo "== Брандмауэр и защита SSH"
SSH_PORT="$(ss -tnlp 2>/dev/null | awk '/sshd/ {n=split($4,a,":"); print a[n]; exit}')"
ufw allow "${SSH_PORT:-22}/tcp" >/dev/null
ufw allow 80/tcp >/dev/null
ufw --force enable >/dev/null
systemctl enable --now fail2ban >/dev/null 2>&1 || true

echo "== Проверка"
curl -fsS -o /dev/null -w "сайт: HTTP %{http_code}\n" http://127.0.0.1/
curl -fsS -o /dev/null -w "API:  HTTP %{http_code}\n" http://127.0.0.1/api/districts
curl -s -o /dev/null -w "404:  HTTP %{http_code}\n" http://127.0.0.1/no-such-page || true

IP="$(hostname -I | awk '{print $1}')"
echo
echo "Готово. Сайт: http://${IP}/    Модерация: http://${IP}/moderation.html"
echo "Вход жителя: любой номер, код 1234."
echo "Вход модератора: ${ADMIN_PHONES%%,*}, код $(grep '^STAFF_CODE=' "$ENV_FILE" | cut -d= -f2)"
echo "Логи: journalctl -u golos -f"
