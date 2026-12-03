# Размещение сайта на сервере одной командой (запускать на своём компьютере, в Windows PowerShell):
#   .\deploy\deploy.ps1 -Server АДРЕС_СЕРВЕРА
# С HTTPS:  .\deploy\deploy.ps1 -Server АДРЕС_СЕРВЕРА -Domain golos.example.ru [-Email почта]
#   -Domain auto — бесплатный адрес вида 203-0-113-5.sslip.io по IP сервера, если своего домена нет.
# Скрипт соберёт архив, скопирует его на сервер и запустит установку (deploy/install.sh).
# Пароль сервера спросят ssh и scp: вводите его сами. Лучше потом перейти на вход по ключу.
param(
    [Parameter(Mandatory = $true)][string]$Server,
    [string]$User = 'root',
    [string]$AdminPhones = '+79990000000',
    [string]$Domain = '',
    [string]$Email = ''
)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$build = Join-Path $PSScriptRoot '_build'
New-Item -ItemType Directory -Force $build | Out-Null
$archive = Join-Path $build 'golos.tar.gz'
if (Test-Path $archive) { Remove-Item $archive }

Write-Host '== Сборка архива'
tar -czf $archive -C $root --exclude=__pycache__ --exclude='*.db' --exclude='.env' --exclude=tests --exclude=_build backend frontend deploy
if ($LASTEXITCODE -ne 0) { throw 'Не удалось собрать архив' }

$target = "$User@$Server"
$ssh = @('-o', 'StrictHostKeyChecking=accept-new')

Write-Host "== Копирование на $Server"
scp @ssh $archive "${target}:/root/golos.tar.gz"
if ($LASTEXITCODE -ne 0) { throw 'Не удалось скопировать архив' }

Write-Host '== Установка на сервере'
$remote = "rm -rf /root/golos-src && mkdir /root/golos-src && tar -xzf /root/golos.tar.gz -C /root/golos-src && ADMIN_PHONES='$AdminPhones' DOMAIN='$Domain' LE_EMAIL='$Email' bash /root/golos-src/deploy/install.sh"
ssh @ssh $target $remote
if ($LASTEXITCODE -ne 0) { throw 'Установка завершилась с ошибкой' }
