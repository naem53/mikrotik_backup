"""
MikroTik Backup - скрипт для параллельного сбора конфигураций с устройств MikroTik и сохранения их в Git репозиторий.

Этот модуль предназначен для автоматизации резервного копирования конфигураций сетевых устройств
MikroTik RouterOS через SSH. Скрипт подключается к списку хостов, выполняет команду /export
(с опцией show-sensitive или без), сохраняет полученные конфигурации в локальный Git репозиторий
и отправляет изменения в удалённый репозиторий. Также поддерживает отправку уведомлений в Telegram.

Основные возможности:
    - Параллельное подключение к множеству устройств MikroTik через SSH
    - Аутентификация по SSH-ключам с проверкой прав доступа к ключам
    - Поддержка чувствительных данных (флаг sensitive для экспорта паролей)
    - Потокобезопасное логирование с блокировками
    - Автоматическое клонирование Git репозитория перед началом работы
    - Сохранение конфигураций в файлы с именем {hostname}.rsc
    - Определение изменений в конфигурациях через Git diff
    - Автоматический коммит и push изменений в удалённый Git репозиторий
    - Отправка уведомлений в Telegram о статусе выполнения
    - Очистка временных файлов после завершения работы
"""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import yaml
from paramiko import AuthenticationException, AutoAddPolicy, SSHClient, SSHException
from yaml import CSafeLoader

from mikrotik_backup.modules import EmailConfig, EmailNotifier, GetBackupConfig, GitManager, TelegramConfig, TelegramNotifier, safe_log


def get_key_path(key_path: str) -> Path:
    """
    Преобразует строку в путь и проверяет существование ключа.

    Args:
        key_path: Путь к файлу ключа (абсолютный или относительный)

    Returns:
        Абсолютный путь к файлу ключа

    Raises:
        FileNotFoundError: Если файл ключа не существует
        ValueError: Если путь указывает на директорию, а не файл
        PermissionError: Если права доступа к ключу небезопасны (слишком открыты)
    """
    path: Path = Path(key_path)

    # Преобразуем в абсолютный путь
    if not path.is_absolute():
        path = Path.cwd() / path

    resolved_path: Path = path.resolve()

    # Проверяем существование
    if not resolved_path.exists():
        raise FileNotFoundError(f"❌ Файл ключа не найден: {resolved_path}")

    # Проверяем, что это файл, а не директория
    if not resolved_path.is_file():
        raise ValueError(f"❌ Путь указывает на директорию, а не на файл: {resolved_path}")

    # Проверяем права доступа (на Unix системах)
    if hasattr(resolved_path, "stat"):
        mode: int = resolved_path.stat().st_mode
        # Проверяем, что ключ не читаем для группы и других
        if mode & 0o077:  # 077 = групповые и другие права
            safe_log("warning", f"Предупреждение: Ключ {resolved_path} имеет открытые права доступа")

    return resolved_path


def get_backup(params: GetBackupConfig) -> str:
    """
    Получает конфигурацию с MikroTik через SSH.

    Args:
        params: Параметры подключения (хост, порт, пользователь, ключ, флаги)

    Returns:
        Конфигурация RouterOS в виде текста

    Raises:
        ConnectionError: При проблемах с подключением
        AuthenticationException: При ошибке аутентификации (paramiko)
        SSHException: При других SSH ошибках (paramiko)
        TimeoutError: При превышении таймаута
        ValueError: При получении пустой или слишком короткой конфигурации
    """
    safe_log("info", f"Подключение к {params.hostname}:{params.port} под пользователем: {params.username}")

    command: str = "/export show-sensitive" if params.sensitive else "/export"

    try:
        with SSHClient() as ssh:
            ssh.set_missing_host_key_policy(AutoAddPolicy())
            ssh.connect(
                params.hostname,
                port=params.port,
                username=params.username,
                key_filename=params.key_file,
                timeout=params.timeout,
                look_for_keys=False,
                allow_agent=False,
            )

            safe_log("info", f"Успешно подключен к {params.hostname}")

            stdin, stdout, stderr = ssh.exec_command(
                command,
                timeout=params.timeout,
            )
            result: str = stdout.read().decode("utf-8", errors="ignore")
            error: str = stderr.read().decode("utf-8", errors="ignore")

            # Проверяем наличие ошибок
            if error:
                safe_log("warning", f"❌ Stderr от {params.hostname}: {error}")

            min_len: int = 10
            # Проверяем, что получили данные
            if not result or len(result.strip()) < min_len:
                raise ValueError(f"❌ Получена пустая или слишком короткая конфигурация от {params.hostname}")

            safe_log("info", f"Успешно получена конфигурация от {params.hostname} ({len(result)} байт)")

            lines: list[str] = result.split("\n")
            if lines and lines[0].startswith("#") and "RouterOS" in lines[0]:
                # Извлекаем версию: всё что после "RouterOS"
                version: str = lines[0].split("RouterOS")[1].strip()
                lines[0] = f"# RouterOS {version}"
                result = "\n".join(lines)
                safe_log("info", f"Заголовок конфигурации изменён на: {lines[0]}")

        return result

    except AuthenticationException as e:
        safe_log("error", f"❌ Ошибка аутентификации для {params.hostname}: {e}")
        raise
    except SSHException as e:
        safe_log("error", f"❌ SSH ошибка для {params.hostname}: {e}")
        raise
    except TimeoutError as e:
        safe_log("error", f"❌ Таймаут подключения к {params.hostname}: {e}")
        raise
    except Exception as e:
        safe_log("error", f"❌ Не удалось подключиться к {params.hostname}: {e}")
        raise ConnectionError(f"❌ Не удалось подключиться к {params.hostname}: {e}") from e


def write_file(filename: str, content: str) -> None:
    """
    Записывает содержимое в файл с проверкой успешности записи.

    Args:
        filename: Имя или путь к файлу для записи
        content: Содержимое для записи в файл

    Raises:
        OSError: Если записано 0 байт или произошла ошибка при записи
        IOError: При других ошибках ввода/вывода

    Note:
        Файл открывается в режиме записи с кодировкой UTF-8.
        После записи выполняется принудительный сброс буфера (flush) и синхронизация (fsync).
    """
    try:
        file_path: Path = Path(filename)

        with Path(filename).open("w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())

        if file_path.stat().st_size == 0:
            raise OSError("Записано 0 байт")

        safe_log("info", f"Файл конфигурации успешно сохранен: {filename} ({len(content)} байт)")

    except Exception as e:
        safe_log("error", f"❌ Ошибка записи файла {filename}: {e}")
        raise OSError(f"❌ Ошибка записи файла {filename}: {e}") from e


def load_config(config_file: str) -> dict[str, Any]:
    """
    Загружает конфигурацию из YAML файла.

    Args:
        config_file: Путь к YAML файлу конфигурации

    Returns:
        Словарь с данными конфигурации (ключи - строки, значения - любые типы)
    """
    safe_log("info", f"Начинаем загрузку конфигурации из yaml файла: {config_file}")

    with Path(config_file).open(encoding="utf-8") as f:
        result: dict[str, Any] = yaml.load(f, Loader=CSafeLoader)
        safe_log("info", "✅ Конфигурация успешно загружена.")
        return result


def parse_telegram_config(config: dict[str, Any]) -> TelegramConfig:
    """
    Парсит конфигурацию Telegram из словаря.

    Args:
        config: Словарь с конфигурацией

    Returns:
        Объект TelegramConfig
    """
    telegram_data = config.get("telegram", {})

    if not telegram_data.get("enabled"):
        return TelegramConfig(enabled=False)

    # Проверяем наличие обязательных параметров
    if telegram_data.get("enabled") and not telegram_data.get("bot_token"):
        safe_log("warning", "Telegram включен, но не указан bot_token. Уведомления не будут работать.")
        return TelegramConfig(enabled=False)

    if telegram_data.get("enabled") and not telegram_data.get("chat_id"):
        safe_log("warning", "Telegram включен, но не указан chat_id. Уведомления не будут работать.")
        return TelegramConfig(enabled=False)

    return TelegramConfig(
        enabled=telegram_data.get("enabled", False),
        bot_token=telegram_data.get("bot_token", ""),
        chat_id=str(telegram_data.get("chat_id", "")),
        chat_name="",  # Будет загружено автоматически
        notify_on_success=telegram_data.get("notify_on_success", True),
        notify_on_failure=telegram_data.get("notify_on_failure", True),
        notify_on_changes=telegram_data.get("notify_on_changes", True),
        parse_mode=telegram_data.get("parse_mode", "html"),
        additional_chat_ids=[str(cid) for cid in telegram_data.get("additional_chat_ids", [])],
    )


def process_host(host_config: dict[str, Any], git_path: str, defaults: dict[str, Any]) -> tuple[str, bool, str | None]:
    """
    Обрабатывает один хост: получает бэкап и сохраняет файл.

    Args:
        host_config: Конфигурация хоста (содержит hostname, username, port, timeout, sensitive, key_file)
        git_path: Путь к директории git для сохранения файлов
        defaults: Словарь с настройками по умолчанию (key_file, username, port, timeout, sensitive)

    Returns:
        Кортеж (hostname, success, error_message):
            - hostname: Имя хоста
            - success: True если успешно, False если ошибка
            - error_message: Текст ошибки или None при успехе
    """
    hostname: str = host_config["hostname"]
    backup_file: str = f"{git_path}/{hostname}.rsc"

    try:
        # Получаем путь к ключу
        key_file: Path = get_key_path(host_config.get("key_file", defaults.get("key_file")))

        # Создаем параметры для get_backup()
        params: GetBackupConfig = GetBackupConfig(
            hostname=hostname,
            username=host_config.get("username", defaults.get("username")),
            key_file=key_file.as_posix(),
            port=host_config.get("port", defaults.get("port", 22)),
            sensitive=host_config.get("sensitive", defaults.get("sensitive", False)),
            timeout=host_config.get("timeout", defaults.get("timeout", 30)),
        )

        result: str = get_backup(params)
        write_file(filename=backup_file, content=result)
        return hostname, True, None

    except Exception as e:
        error_msg: str = str(e)
        safe_log("error", f"❌ Ошибка на {hostname}: {error_msg}")
        return hostname, False, error_msg


def process_hosts_parallel(config: dict[str, Any], defaults: dict[str, Any]) -> dict[str, list]:
    """
    Параллельная обработка хостов с использованием ThreadPoolExecutor.

    Args:
        config: Основная конфигурация, содержащая:
            - hosts: список конфигураций хостов
            - git.path: путь к git директории
            - parallel.max_workers: количество параллельных потоков (по умолчанию 5)
            - parallel.timeout_per_host: таймаут на один хост в секундах (по умолчанию 60)
        defaults: Словарь с настройками по умолчанию для хостов

    Returns:
        Словарь с двумя ключами:
            - "successful": список успешно обработанных хостов (list[str])
            - "failed": список хостов с ошибками (list[dict]), каждый dict содержит "hostname" и "error"
    """
    max_workers: int = config.get("parallel", {}).get("max_workers", 5)
    timeout_per_host: int = config.get("parallel", {}).get("timeout_per_host", 60)

    results: dict[str, list] = {
        "successful": [],
        "failed": [],
    }

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_host: dict = {
            executor.submit(
                process_host,
                host_config,
                config["git"]["path"],
                defaults,
            ): host_config["hostname"]
            for host_config in config["hosts"]
        }

        for future in as_completed(future_to_host, timeout=timeout_per_host * len(config["hosts"])):
            hostname: str = future_to_host[future]
            try:
                hostname_result: str
                success: bool
                error_msg: str | None

                hostname_result, success, error_msg = future.result(timeout=timeout_per_host)

                if success:
                    results["successful"].append(hostname_result)
                    safe_log("info", f"✅ Хост {hostname_result} успешно обработан")
                else:
                    results["failed"].append({"hostname": hostname_result, "error": error_msg})
            except Exception as exc:
                safe_log("error", f"❌ Хост {hostname} завершился с исключением: {exc}")
                results["failed"].append({"hostname": hostname, "error": str(exc)})

    return results


def print_statistics(results: dict[str, list[Any]]) -> None:
    """
    Выводит статистику обработки хостов.

    Args:
        results: Словарь с результатами обработки, содержащий:
            - "successful": список успешно обработанных хостов (list[str])
            - "failed": список словарей с ошибками, каждый словарь содержит
              "hostname" (str) и "error" (str)
    """
    safe_log("info", "=" * 50)
    safe_log("info", f"Обработка завершена. Успешно: {len(results['successful'])}, Ошибок: {len(results['failed'])}")

    if results["failed"]:
        safe_log("info", "Список хостов с ошибками:")
        for failed in results["failed"]:
            safe_log("info", f"  - {failed['hostname']}: {failed['error']}")


def commit_changes(git_manager: GitManager, results: dict[str, list[Any]], commit_message_template: str) -> list[str]:
    """
    Коммитит изменения в Git.

    Args:
        git_manager: Менеджер Git репозитория (должен быть уже клонирован)
        results: Словарь с результатами обработки, содержащий ключ "successful" (список успешных хостов)
        commit_message_template: Шаблон сообщения коммита (к нему через пробел добавится список хостов)

    Returns:
        Список хостов, в которых были обнаружены изменения
    """
    if not results["successful"]:
        safe_log("warning", "Нет успешных бэкапов для обработки")
        return []

    changed_hosts: list[str] = git_manager.get_changed_hosts()
    if changed_hosts:
        safe_log("info", f"Хосты в конфигурации которых были изменения: {changed_hosts}")

    add_success: bool
    files_added: bool

    add_success, files_added = git_manager.add()

    if files_added and changed_hosts:
        commit_message: str = f"{commit_message_template} {', '.join(changed_hosts)}"
        safe_log("info", f"Коммитим изменения для хостов: {', '.join(changed_hosts)}")

        if git_manager.commit(commit_message):
            git_manager.push()
        else:
            safe_log("warning", "Не удалось создать коммит")
    elif not changed_hosts:
        safe_log("info", "Нет изменений в конфигурациях. Коммит не требуется.")
    else:
        safe_log("info", "Нет файлов для добавления в Git")

    return changed_hosts


def parse_email_config(config: dict[str, Any]) -> EmailConfig:
    """Парсит email конфигурацию."""
    email_data = config.get("email", {})

    if not email_data.get("enabled"):
        return EmailConfig(enabled=False)

    required_fields = [
        "smtp_host",
        "username",
        "password",
        "from_email",
        "to_emails",
    ]

    for field in required_fields:
        if not email_data.get(field):
            safe_log(
                "warning",
                f"Email включен, но отсутствует параметр: {field}",
            )
            return EmailConfig(enabled=False)

    return EmailConfig(
        enabled=email_data.get("enabled", False),
        smtp_host=email_data.get("smtp_host", ""),
        smtp_port=email_data.get("smtp_port", 587),
        username=email_data.get("username", ""),
        password=email_data.get("password", ""),
        from_email=email_data.get("from_email", ""),
        to_emails=email_data.get("to_emails", []),
        use_ssl=email_data.get("use_ssl", False),
        use_tls=email_data.get("use_tls", True),
        notify_on_success=email_data.get(
            "notify_on_success",
            True,
        ),
        notify_on_failure=email_data.get(
            "notify_on_failure",
            True,
        ),
        notify_on_changes=email_data.get(
            "notify_on_changes",
            True,
        ),
    )


def main() -> None:
    """Главная функция с поддержкой Telegram уведомлений."""
    # Загружаем конфигурацию
    config: dict[str, Any] = load_config("config.yaml")
    git_config: dict[str, Any] = config["git"]
    defaults: dict[str, Any] = config.get("defaults", {})

    # Парсим Telegram конфигурацию
    telegram_config = parse_telegram_config(config)
    notifier = TelegramNotifier(telegram_config) if telegram_config.enabled else None

    # Парсим Email конфигурацию
    email_config = parse_email_config(config)
    email_notifier = EmailNotifier(email_config) if email_config.enabled else None

    # Инициализируем Git менеджер
    manager: GitManager = GitManager(
        repo_url=git_config["url"],
        branch=git_config["branch"],
        username=git_config["username"],
        password=git_config["password"],
        destination_path=git_config["path"],
    )
    clone_status: bool = manager.clone()

    changed_hosts: list[str] = []

    if clone_status:
        # Обрабатываем хосты
        results: dict[str, list[Any]] = process_hosts_parallel(config, defaults)

        # Выводим статистику
        print_statistics(results)

        # Коммитим изменения
        changed_hosts = commit_changes(manager, results, git_config["commit_message"])

        # Отправляем уведомление в телеграмм
        if notifier:
            notifier.send_complete_notification(
                results,
                changed_hosts,
            )

        # Отправляем уведомление на почту
        if email_notifier:
            email_notifier.send_complete_notification(
                results,
                changed_hosts,
            )

        # Очищаем временные файлы
        manager.cleanup()


if __name__ == "__main__":
    main()
