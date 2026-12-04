#!/usr/bin/env bash
# Установка «Голоса Горожанина» на чистый сервер Debian или Ubuntu.
# Запускать от root из распакованной папки проекта:  bash deploy/install.sh
# Повторный запуск обновляет код и сохраняет базу данных и настройки; перед обновлением база копируется в /var/lib/golos/backups.
#
# HTTPS (по желанию):  DOMAIN=golos.example.ru LE_EMAIL=почта@example.ru bash deploy/install.sh
#   DOMAIN=auto — адрес вида 203-0-113-5.sslip.io: бесплатный домен по IP-адресу сервера, если своего нет.
#   Сертификат Let's Encrypt выпускает certbot (запуск скрипта с DOMAIN означает согласие с условиями Let's Encrypt).
#   Домен запоминается в /etc/golos.env, при следующих запусках HTTPS сохраняется сам.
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
apt-get install -y python3 python3-venv python3-pip nginx ufw fail2ban curl openssl sqlite3

IP="$(hostname -I | awk '{print $1}')"

echo "== Резервная копия базы"
if [ -f "$DATA/demo.db" ]; then
  mkdir -p "$DATA/backups"
  STAMP="$(date +%Y%m%d-%H%M%S)"
  # sqlite3 .backup даёт целостную копию даже во время работы; без него — обычное копирование
  if command -v sqlite3 >/dev/null; then sqlite3 "$DATA/demo.db" ".backup '$DATA/backups/demo-$STAMP.db'"; else cp "$DATA/demo.db" "$DATA/backups/demo-$STAMP.db"; fi
  ls -1t "$DATA"/backups/demo-*.db | tail -n +11 | xargs -r rm -f  # хранить 10 последних копий
  echo "копия: $DATA/backups/demo-$STAMP.db"
fi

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
# лимиты подачи идей (шаг 1); на старых установках строк ещё нет
grep -q '^MAX_IDEAS_PER_DAY=' "$ENV_FILE" || echo 'MAX_IDEAS_PER_DAY=10' >> "$ENV_FILE"
grep -q '^MAX_IDEAS_PENDING=' "$ENV_FILE" || echo 'MAX_IDEAS_PENDING=3' >> "$ENV_FILE"
# машинный перевод идей (Яндекс Переводчик): ключ передаётся только при запуске с -Translate, потом хранится здесь
if [ -n "${YANDEX_CLOUD_API_KEY:-}" ]; then
  sed -i '/^YANDEX_CLOUD_API_KEY=/d;/^YANDEX_CLOUD_FOLDER=/d' "$ENV_FILE"
  echo "YANDEX_CLOUD_FOLDER=${YANDEX_CLOUD_FOLDER:-}" >> "$ENV_FILE"
  echo "YANDEX_CLOUD_API_KEY=${YANDEX_CLOUD_API_KEY}" >> "$ENV_FILE"
  echo "перевод идей включён"
fi
# домен для HTTPS: из переменной запуска или из прошлой установки
DOMAIN="${DOMAIN:-$(grep '^GOLOS_DOMAIN=' "$ENV_FILE" | cut -d= -f2 || true)}"
[ "$DOMAIN" = "auto" ] && DOMAIN="${IP//./-}.sslip.io"
if [ -n "$DOMAIN" ]; then
  sed -i '/^GOLOS_DOMAIN=/d' "$ENV_FILE"
  echo "GOLOS_DOMAIN=$DOMAIN" >> "$ENV_FILE"
fi
# уведомления на телефон (Web Push): ключ сервера создаётся один раз и дальше хранится здесь
if ! grep -Eq '^VAPID_PRIVATE_KEY=.+' "$ENV_FILE"; then
  sed -i '/^VAPID_PRIVATE_KEY=/d' "$ENV_FILE"
  echo "VAPID_PRIVATE_KEY=$("$APP/venv/bin/python" -c 'import base64; from cryptography.hazmat.primitives.asymmetric import ec; k = ec.generate_private_key(ec.SECP256R1()); print(base64.urlsafe_b64encode(k.private_numbers().private_value.to_bytes(32, "big")).rstrip(b"=").decode())')" >> "$ENV_FILE"
  echo "ключ уведомлений на телефон создан"
fi
# контакт для служб уведомлений: адрес сайта по HTTPS (без домена — страница проекта)
sed -i '/^VAPID_SUBJECT=/d' "$ENV_FILE"
if [ -n "$DOMAIN" ]; then echo "VAPID_SUBJECT=https://$DOMAIN" >> "$ENV_FILE"; else echo "VAPID_SUBJECT=https://github.com/anonim476/sakha_vote" >> "$ENV_FILE"; fi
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
if [ -n "$DOMAIN" ]; then
  sed -i "s/server_name _;/server_name $DOMAIN;/" /etc/nginx/conf.d/golos.conf
  # браузер запомнит, что сайт открывается только по HTTPS (по HTTP заголовок игнорируется)
  sed -i 's|    # HSTS|    add_header Strict-Transport-Security "max-age=31536000" always;|' /etc/nginx/conf.d/golos.conf
fi
nginx -t
systemctl enable nginx >/dev/null
systemctl restart nginx

if [ -n "$DOMAIN" ]; then
  echo "== HTTPS для $DOMAIN"
  apt-get install -y certbot python3-certbot-nginx >/dev/null
  ufw allow 443/tcp >/dev/null || true
  if [ -d "/etc/letsencrypt/live/$DOMAIN" ]; then
    # сертификат уже есть: nginx-конфиг заменён новым, поэтому сертификат подключается заново (без нового выпуска)
    certbot install --nginx --cert-name "$DOMAIN" -d "$DOMAIN" --redirect --non-interactive
  else
    if [ -n "${LE_EMAIL:-}" ]; then MAIL=(--email "$LE_EMAIL"); else MAIL=(--register-unsafely-without-email); fi
    certbot --nginx -d "$DOMAIN" --redirect --agree-tos --non-interactive "${MAIL[@]}"
  fi
  nginx -t && systemctl reload nginx
fi

echo "== Брандмауэр и защита SSH"
SSH_PORT="$(ss -tnlp 2>/dev/null | awk '/sshd/ {n=split($4,a,":"); print a[n]; exit}')"
ufw allow "${SSH_PORT:-22}/tcp" >/dev/null
ufw allow 80/tcp >/dev/null
ufw --force enable >/dev/null
systemctl enable --now fail2ban >/dev/null 2>&1 || true

echo "== Проверка"
# с доменом nginx отвечает только на своё имя (по IP — 404), поэтому проверяем через домен, но на этом же сервере
if [ -n "$DOMAIN" ]; then
  LOCAL="https://$DOMAIN"; RESOLVE=(--resolve "$DOMAIN:443:127.0.0.1")
else
  LOCAL="http://127.0.0.1"; RESOLVE=()
fi
curl -fsS "${RESOLVE[@]}" -o /dev/null -w "сайт: HTTP %{http_code}\n" "$LOCAL/"
curl -fsS "${RESOLVE[@]}" -o /dev/null -w "API:  HTTP %{http_code}\n" "$LOCAL/api/districts"
curl -s "${RESOLVE[@]}" -o /dev/null -w "404:  HTTP %{http_code}\n" "$LOCAL/no-such-page" || true

if [ -n "$DOMAIN" ]; then
  curl -fsS -o /dev/null -w "HTTPS: HTTP %{http_code}
" "https://$DOMAIN/" || echo "HTTPS пока не отвечает: проверьте A-запись домена и порт 443" >&2
  SITE="https://$DOMAIN"
else
  SITE="http://$IP"
fi
echo
echo "Готово. Сайт: $SITE/    Модерация: $SITE/moderation.html"
echo "Вход жителя: любой номер, код 1234."
echo "Вход модератора: ${ADMIN_PHONES%%,*}, код $(grep '^STAFF_CODE=' "$ENV_FILE" | cut -d= -f2)"
echo "Логи: journalctl -u golos -f"
