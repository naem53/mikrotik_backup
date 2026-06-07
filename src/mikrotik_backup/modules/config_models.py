"""Модуль конфигураций."""

from dataclasses import dataclass, field
from typing import Literal


@dataclass(slots=True)
class EmailConfig:
    """Конфигурация Email уведомлений.

    Содержит все необходимые параметры для настройки SMTP подключения
    и отправки уведомлений о результатах бэкапов MikroTik.

    Attributes:
        enabled: Флаг включения/отключения отправки email уведомлений.
        smtp_host: Адрес SMTP сервера (например, smtp.gmail.com).
        smtp_port: Порт SMTP сервера (обычно 587 для TLS, 465 для SSL).
        username: Имя пользователя для авторизации на SMTP сервере.
        password: Пароль для авторизации на SMTP сервере.
        from_email: Email адрес отправителя.
        to_emails: Список email адресов получателей.
        use_ssl: Использовать SSL соединение (SMTPS, обычно порт 465).
        use_tls: Использовать TLS соединение (STARTTLS, обычно порт 587).
        notify_on_success: Отправлять уведомление при успешном выполнении бэкапа.
        notify_on_failure: Отправлять уведомление при возникновении ошибок.
        notify_on_changes: Отправлять уведомление при обнаружении изменений в конфигурациях.
    """

    enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    username: str = ""
    password: str = ""
    from_email: str = ""
    to_emails: list[str] = field(default_factory=list)
    use_ssl: bool = False
    use_tls: bool = True
    notify_on_success: bool = True
    notify_on_failure: bool = True
    notify_on_changes: bool = True


@dataclass
class TelegramConfig:
    """
    Конфигурация Telegram уведомлений.

    Attributes:
        enabled: Включены ли уведомления
        bot_token: Токен Telegram бота
        chat_id: ID чата для отправки
        chat_name: Имя чата (загружается автоматически)
        notify_on_success: Уведомлять об успешном выполнении
        notify_on_failure: Уведомлять об ошибках
        notify_on_changes: Уведомлять об изменениях
        parse_mode: Формат сообщения ("html" или "markdown")
        additional_chat_ids: Дополнительные ID чатов
    """

    enabled: bool = False
    bot_token: str = ""
    chat_id: str = ""
    chat_name: str = ""
    notify_on_success: bool = True
    notify_on_failure: bool = True
    notify_on_changes: bool = True
    parse_mode: Literal["html", "markdown"] = "html"
    additional_chat_ids: list[str] = field(default_factory=list)


@dataclass
class GetBackupConfig:
    """
    Конфигурация подключения для получения резервной копии через get_backup().

    Attributes:
        hostname: Адрес хоста (IP или доменное имя) для подключения.
        username: Имя пользователя для аутентификации на удалённом хосте.
        key_file: Путь к файлу приватного SSH-ключа.
        port: Порт для SSH-подключения (по умолчанию 22).
        sensitive: Флаг, указывающий, содержит ли параметр чувствительные данные
                   в экспортируемом конфиге. По умолчанию False.
        timeout: Таймаут подключения в секундах (по умолчанию 30).
    """

    hostname: str
    username: str
    key_file: str
    port: int = 22
    sensitive: bool = False
    timeout: int = 30
