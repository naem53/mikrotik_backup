# MikroTik Backup

Скрипт для автоматизированного сбора конфигураций с устройств MikroTik RouterOS через SSH и сохранения их в Git репозиторий.

## Особенности

- Экспортируемый конфиг не сохраняется на самом роутере
- Параллельное подключение к нескольким устройствам
- Аутентификация по SSH-ключам с проверкой прав доступа
- Поддержка экспорта чувствительных данных (пароли, ключи)
- Потокобезопасное логирование
- Автоматический commit и push в Git
- Определение изменений в конфигурациях через diff
- Автоматическая очистка временных файлов

## Требования

- Python 3.12 или выше
- SSH доступ к устройствам MikroTik
- Git репозиторий для хранения бэкапов

## Подготовка mikrotik

1. Создайте группу с права для получения резервных копий, например `backup`:
```bash
/user group add name=backup policy="ssh,read,sensitive,!local,!telnet,!ftp,\
    !reboot,!write,!policy,!test,!winbox,!password,!web,!sniff,!api,!romon,!rest-api"
```

2. Добавьте пользователя `backup`, назначте его в группу `backup`:
```bash
 /user add name=backup group=backup comment=backup
 /user expire-password backup
```

3. Создайте или используйте существующий, нужно добавить открытую часть rsa ключа пользователю `backup`:
```bash
/user ssh-keys add user=backup key="ssh-rsa AAAA..."
```

## Установка

1. Клонирование репозитория:
```bash
git clone https://github.com/naem53/mikrotik-backup.git
cd mikrotik-backup
```

2. Установка глобальных зависимостей:
```bash
pip install --upgrade poetry poetry-dotenv-plugin
```

3. Установка зависимостей проекта:
```bash
poetry install
```

## Запуск без использования docker

Запуск:
```bash
poetry run backup
```

## Запуск через docker

Измените интервал/переодичность запуска скрипта `cron` в docker/crontabs/root.

В docker/ размещены Dockerfile и Dockerfile.ca:
- Dockerfile - интрукция сборки без собственных сертификатов
- Dockerfile.ca - инструкция сборки с self-managed сертификатом, но нужно сертификат
или цепочку сертификатов положить в корень проекта для добавления его в image.

Перед запуском измените в `docker-compose.yaml` Dockerfile на нужный Вам.

Запуск:

1. Установите docker.

2. Запускаем через `docker compose`:
```bash
docker compose up -d --build
```

3. Смотрим логи:
```bash
docker compose logs -f
```

## Конфигурация

Создайте файл `config.yaml`, для примера используйте файл `config.example.yaml`:

```yaml
git:
  url: https://github.com/user/backups.git
  branch: main
  username: your-github-username
  password: your-github-token
  path: /tmp/mikrotik_backups
  commit_message: "Update backups for hosts:"

parallel:
  max_workers: 10
  timeout_per_host: 60

telegram:
  enabled: true
  bot_token: "1234567890:ABCdefGHIJKLMNOPQRSTUVWXYZ"  # Токен вашего бота от @BotFather
  chat_id: "-34534534534"      # ID чата или пользователя для отправки уведомлений
  notify_on_success: true      # Уведомлять всегда (даже если нет ошибок и изменений)
  notify_on_changes: true      # Уведомлять об изменениях
  notify_on_failure: true      # Уведомлять об ошибках
  parse_mode: "html"           # "html" или "markdown"
  # additional_chat_ids:         # Опционально: дополнительные получатели
  #   - "567563345"
  #   - "555555555"

email:
  enabled: true
  smtp_host: smtp.mail.com
  smtp_port: 465
  username: "mail"
  password: "password"
  from_email: "backup@mail.com"
  to_emails:
    - "admin@example.com"
    - "it@example.com"
  use_ssl: true
  use_tls: false
  notify_on_success: true
  notify_on_changes: true
  notify_on_failure: true

defaults:
  username: admin
  key_file: /home/user/.ssh/id_rsa
  port: 22
  sensitive: false
  timeout: 30

hosts:
  - hostname: 192.168.1.1
  - hostname: 192.168.1.2
    username: backup_user
    port: 2222
    sensitive: true
```

Пример вывода:

```bash
INFO: Начинаем загрузку конфигурации из yaml файла: config.yaml
INFO: Конфигурация успешно загружена.
INFO: Клонирование репозитория в /tmp/mikrotik_backups
INFO: Репозиторий успешно клонирован
INFO: Подключение к 192.168.1.1:22 под пользователем: admin
INFO: Успешно подключен к 192.168.1.1
INFO: Успешно получена конфигурация (15234 байт)
INFO: Хост 192.168.1.1 успешно обработан
INFO: Обработка завершена. Успешно: 2, Ошибок: 0
INFO: Коммитим изменения
INFO: Изменения успешно запушены
INFO: Директория удалена
```

## Описание классов, методов и функций скрипта

<!-- AUTO_DOCS -->
<!-- /AUTO_DOCS -->
