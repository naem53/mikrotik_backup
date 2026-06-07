"""
Модуль для отправки уведомлений через Telegram Bot API.

Содержит реализацию синхронного уведомителя `TelegramNotifier`,
который используется для:
- отправки текстовых уведомлений в Telegram;
- получения и кэширования информации о чатах;
- формирования итоговых отчетов о backup-процессах MikroTik;
- логирования результатов отправки сообщений.

Основные возможности:
- поддержка нескольких чатов;
- автоматическое определение имен чатов;
- форматирование сообщений с использованием HTML/Markdown;
- отправка сводной статистики по успешным и ошибочным операциям;
- обработка сетевых ошибок и логирование исключений.

Classes:
    TelegramNotifier:
        Сервис для отправки Telegram-уведомлений.

Dependencies:
    - niquests
    - datetime
    - TelegramConfig
    - safe_log

Example:
    >>> config = TelegramConfig(enabled=True, bot_token="TOKEN", chat_id="123456789")
    >>> notifier = TelegramNotifier(config)
    >>> notifier.send_message("Backup completed successfully")
"""

from datetime import datetime
from typing import Final, TypedDict

import niquests

from .config_models import TelegramConfig
from .safe_log import safe_log

HTTP_OK: Final[int] = 200
REQUEST_TIMEOUT: Final[int] = 10
MAX_HOSTS: Final[int] = 15
MAX_FAILED_HOSTS: Final[int] = 10
MAX_ERROR_LENGTH: Final[int] = 80
TIMESTAMP_FORMAT: Final[str] = "%Y-%m-%d %H:%M:%S"


class FailedHost(TypedDict):
    """
    Информация об ошибке обработки хоста.

    Attributes:
        hostname:
            Имя хоста, на котором произошла ошибка.

        error:
            Текст ошибки.
    """

    hostname: str
    error: str


class BackupResults(TypedDict):
    """
    Результаты backup-процесса.

    Attributes:
        successful:
            Список успешно обработанных хостов.

        failed:
            Список ошибок обработки хостов.
    """

    successful: list[str]
    failed: list[FailedHost]


class TelegramNotifier:
    """
    Синхронный сервис для отправки уведомлений через Telegram Bot API.

    Класс отвечает за:
    - отправку текстовых сообщений в один или несколько Telegram-чатов;
    - получение и кэширование информации о чатах;
    - формирование итоговых уведомлений о выполнении backup-задач;
    - логирование успешных и ошибочных операций отправки.

    Использует Telegram Bot API через HTTP-запросы библиотеки `niquests`.

    Attributes:
        config (TelegramConfig):
            Конфигурация Telegram-уведомлений.

        base_url (str):
            Базовый URL Telegram Bot API для текущего бота.

        chat_cache (dict[str, str]):
            Кэш отображаемых имен чатов по их ID.

    Example:
        >>> config = TelegramConfig(enabled=True, bot_token="TOKEN", chat_id="123456")
        >>> notifier = TelegramNotifier(config)
        >>> notifier.send_message("Backup completed")

    Notes:
        - Поддерживаются личные чаты, группы, супергруппы и каналы.
        - Имена чатов автоматически загружаются через метод `getChat`.
        - При ошибках сетевого взаимодействия исключения не пробрасываются наружу,
          а логируются через `safe_log`.
    """

    def __init__(self, config: TelegramConfig) -> None:
        """
        Инициализирует экземпляр TelegramNotifier.

        Создает базовый URL для Telegram Bot API, инициализирует кэш
        имен чатов и при необходимости заранее загружает информацию
        об основном и дополнительных чатах.

        Args:
            config (TelegramConfig):
                Конфигурация Telegram-уведомлений.

        Attributes:
            config (TelegramConfig):
                Сохраненная конфигурация уведомителя.

            base_url (str):
                URL Telegram Bot API для текущего бота.

            chat_cache (dict[str, str]):
                Кэш имен чатов, где ключ — ID чата.

        Notes:
            Предзагрузка информации о чатах выполняется только если
            уведомления включены (`config.enabled == True`).
        """
        self.config: TelegramConfig = config
        self.base_url: str = f"https://api.telegram.org/bot{config.bot_token}"
        self.chat_cache: dict[str, str] = {}  # Кэш для имен чатов

        # Загружаем имя чата при инициализации
        if config.enabled and config.chat_id:
            self._load_chat_name(config.chat_id)
            for additional_id in config.additional_chat_ids:
                self._load_chat_name(additional_id)

    def _load_chat_name(self, chat_id: str) -> None:
        """
        Загружает и кэширует имя Telegram-чата по его ID.

        Выполняет запрос к Telegram Bot API (`getChat`) и определяет
        читаемое имя чата в зависимости от его типа:
        личный чат, группа, супергруппа или канал.

        Args:
            chat_id (str):
                Идентификатор Telegram-чата.

        Notes:
            - Если информация о чате уже находится в кэше,
            повторный запрос не выполняется.
            - При ошибке API или сетевом исключении сохраняется
            fallback-значение вида `Chat <id>`.
            - Все ошибки логируются через `safe_log`.
        """
        if chat_id in self.chat_cache:
            return

        try:
            # Пробуем получить информацию о чате
            response: niquests.Response = niquests.get(
                f"{self.base_url}/getChat",
                params={"chat_id": chat_id},
                timeout=REQUEST_TIMEOUT,
            )

            if response.status_code == HTTP_OK:
                chat_info: dict[str, object] = response.json()

                if bool(chat_info.get("ok")):
                    result: dict[str, object] = chat_info.get("result", {})

                    # Определяем тип чата и получаем имя
                    chat_type: str = str(result.get("type", ""))
                    chat_name: str

                    if chat_type == "private":
                        # Личный чат - берем имя пользователя
                        first_name: str = str(result.get("first_name", ""))
                        last_name: str = str(result.get("last_name", ""))
                        username: str = str(result.get("username", ""))
                        # fmt: off
                        chat_name = (
                            f"@{username}"
                            if username
                            else f"{first_name} {last_name}".strip()
                        )
                        # fmt: on
                    elif chat_type == "group":
                        # Обычная группа
                        chat_name = str(result.get("title", f"Group {chat_id}"))
                    elif chat_type == "supergroup":
                        # Супергруппа
                        chat_name = str(result.get("title", f"Supergroup {chat_id}"))
                    elif chat_type == "channel":
                        # Канал
                        chat_name = str(result.get("title", f"Channel {chat_id}"))
                    else:
                        chat_name = f"Chat {chat_id}"

                    self.chat_cache[chat_id] = chat_name
                    safe_log("info", f"📱 Загружена информация о чате: {chat_name} (ID: {chat_id})")
                else:
                    self.chat_cache[chat_id] = f"Unknown Chat ({chat_id})"
            else:
                self.chat_cache[chat_id] = f"Chat {chat_id}"
        except Exception as e:
            safe_log("warning", f"Не удалось получить имя чата {chat_id}: {e}")
            self.chat_cache[chat_id] = f"Chat {chat_id}"

    def get_chat_name(self, chat_id: str) -> str:
        """
        Возвращает отображаемое имя Telegram-чата.

        Если имя отсутствует в кэше, выполняется попытка
        загрузить информацию о чате через Telegram API.

        Args:
            chat_id (str):
                Идентификатор Telegram-чата.

        Returns:
            str:
                Имя чата или fallback-значение вида `Chat <id>`.
        """
        if chat_id not in self.chat_cache:
            self._load_chat_name(chat_id)
        return self.chat_cache.get(chat_id, f"Chat {chat_id}")

    def send_message(
        self,
        message: str,
        chat_id: str | None = None,
    ) -> bool:
        """
        Отправляет текстовое сообщение в Telegram.

        Сообщение может быть отправлено:
        - в указанный чат;
        - в основной чат из конфигурации;
        - во все дополнительные чаты из конфигурации.

        Args:
            message (str):
                Текст сообщения.

            chat_id (str | None, optional):
                ID целевого чата. Если не указан,
                используется основной чат из конфигурации.

        Returns:
            bool:
                True, если сообщение успешно отправлено
                во все целевые чаты, иначе False.

        Notes:
            - Используется метод Telegram Bot API `sendMessage`.
            - Форматирование сообщения определяется параметром
            `config.parse_mode`.
            - Ошибки отправки и исключения логируются через `safe_log`.
        """
        if not self.config.enabled:
            return False

        # fmt: off
        target_chats: list[str | None] = (
            [chat_id]
            if chat_id
            else [self.config.chat_id]
        )
        # fmt: on

        target_chats.extend(self.config.additional_chat_ids)

        success: bool = True

        for target in target_chats:
            if not target:
                continue

            payload: dict[str, str | None] = {
                "chat_id": target,
                "text": message,
                "parse_mode": self.config.parse_mode,
            }

            try:
                response: niquests.Response = niquests.post(
                    f"{self.base_url}/sendMessage",
                    json=payload,
                    timeout=REQUEST_TIMEOUT,
                )

                if response.status_code == HTTP_OK:
                    chat_name: str = self.get_chat_name(target)

                    safe_log(
                        "info",
                        f"✅ Telegram уведомление отправлено в чат: {chat_name}",
                    )

                else:
                    safe_log(
                        "error",
                        f"❌ Ошибка отправки Telegram в чат {target}: {response.status_code} - {response.text}",
                    )

                    success = False

            except Exception as e:
                safe_log(
                    "error",
                    f"❌ Исключение при отправке Telegram в чат {target}: {e}",
                )

                success = False

        return success

    def _should_send_notification(
        self,
        results: BackupResults,
        changed_hosts: list[str],
    ) -> bool:
        """
        Определяет, нужно ли отправлять уведомление на основе конфигурации.

        Анализирует результаты backup-операции и сопоставляет их с настройками
        уведомлений. Логика проверки имеет следующий приоритет:

        1. Если есть ошибки - проверяется флаг `notify_on_failure`
        2. Если нет ошибок, но есть изменения - проверяется флаг `notify_on_changes`
        3. Если нет ни ошибок, ни изменений - проверяется флаг `notify_on_success`

        Args:
            results (BackupResults):
                Результаты обработки хостов, содержащие список успешных
                и ошибочных операций.

            changed_hosts (list[str]):
                Список хостов с обнаруженными изменениями.

        Returns:
            bool:
                True - уведомление нужно отправить,
                False - уведомление нужно пропустить согласно настройкам.

        Examples:
            >>> # Настройки: notify_on_failure=True, notify_on_changes=False
            >>> results_with_errors = {"successful": [], "failed": [{"hostname": "r1", "error": "err"}]}
            >>> notifier._should_send_notification(results_with_errors, [])
            True  # Есть ошибки и notify_on_failure=True

            >>> # Настройки: notify_on_success=False, notify_on_changes=False
            >>> results_ok = {"successful": ["r1"], "failed": []}
            >>> notifier._should_send_notification(results_ok, [])
            False  # Нет ошибок, нет изменений, но notify_on_success=False
        """
        has_errors: bool = len(results["failed"]) > 0
        has_changes: bool = len(changed_hosts) > 0

        # Приоритет: ошибки > изменения > успех
        if has_errors:
            return self.config.notify_on_failure

        if has_changes:
            return self.config.notify_on_changes

        # Нет ошибок и нет изменений - успешное выполнение
        return self.config.notify_on_success

    def send_complete_notification(
        self,
        results: BackupResults,
        changed_hosts: list[str],
    ) -> None:
        """
        Отправляет итоговое уведомление о выполнении backup-процесса в Telegram.

        Метод анализирует результаты backup-операции и отправляет уведомление
        только в том случае, если это соответствует настройкам конфигурации:

        - При наличии ошибок: уведомление отправляется, если `notify_on_failure = True`
        - При наличии изменений: уведомление отправляется, если `notify_on_changes = True`
        - При успешном выполнении (без ошибок и изменений): уведомление отправляется,
        если `notify_on_success = True`

        Если уведомления в Telegram отключены глобально (`enabled = False`),
        метод завершает работу без отправки сообщения.

        Args:
            results (BackupResults):
                Структурированный результат обработки хостов, содержащий:
                - successful (list[str]): Список успешно обработанных хостов
                - failed (list[FailedHost]): Список ошибок с информацией о хостах

            changed_hosts (list[str]):
                Список хостов, в конфигурациях которых обнаружены изменения
                по сравнению с предыдущим бэкапом в Git.

        Returns:
            None

        Notes:
            - Формирование сообщения происходит поэтапно через вспомогательные методы:
            `_build_base_message`, `_add_successful_hosts`, `_add_changed_hosts`,
            `_add_failed_hosts`, `_add_timestamp`
            - Логирование факта пропуска уведомления выполняется через `safe_log`
            - Итоговое сообщение отправляется методом `send_message` во все
            настроенные чаты (основной и дополнительные)

        Examples:
            >>> results = {"successful": ["router1", "router2"], "failed": [{"hostname": "router3", "error": "Connection timeout"}]}
            >>> changed_hosts = ["router1"]
            >>> notifier.send_complete_notification(results, changed_hosts)
            # Уведомление будет отправлено только если есть ошибки
            # или изменения, либо включена опция notify_on_success

            >>> # При настройках: notify_on_success=False, notify_on_changes=False,
            >>> # notify_on_failure=True - уведомление отправится только при ошибках

        See Also:
            _should_send_notification: Логика определения необходимости отправки
            send_message: Метод отправки сообщения в Telegram
        """
        if not self.config.enabled:
            return

        if not self._should_send_notification(results, changed_hosts):
            safe_log("info", "Telegram уведомление пропущено")
            return

        # Формируем единое сообщение со статистикой
        message: str = self._build_base_message(results, changed_hosts)
        message = self._add_successful_hosts(message, results["successful"])
        message = self._add_changed_hosts(message, changed_hosts)
        message = self._add_failed_hosts(message, results["failed"])
        message = self._add_timestamp(message)

        self.send_message(message)

    def _build_base_message(
        self,
        results: BackupResults,
        changed_hosts: list[str],
    ) -> str:
        """
        Формирует базовую часть итогового уведомления.

        Создает блок со статусом выполнения и общей статистикой:
        количеством успешных, измененных и ошибочных хостов.

        Args:
            results (BackupResults):
                Результаты обработки хостов.

            changed_hosts (list[str]):
                Список хостов с изменениями.

        Returns:
            str:
                Базовая часть сообщения.
        """
        # fmt: off
        total_hosts: int = (
            len(results["successful"]) +
            len(results["failed"])
        )
        # fmt: on

        changed_count: int = len(changed_hosts)

        status_icon: str
        status_text: str

        # Определяем статус выполнения
        if results["failed"]:
            if results["successful"]:
                status_icon = "⚠️"
                status_text = "Частичное выполнение"
            else:
                status_icon = "❌"
                status_text = "Ошибка выполнения"
        else:
            status_icon = "✅"
            status_text = "Успешное выполнение"

        # fmt: off
        message: str = (
            f"{status_icon} "
            f"<b>MikroTik Backup - {status_text}</b>\n\n"
        )
        # fmt: on

        message += "📊 <b>Статистика:</b>\n"
        message += f"   • Всего хостов: {total_hosts}\n"
        message += f"   • ✅ Успешно: {len(results['successful'])}\n"
        message += f"   • 🔄 Изменено: {changed_count}\n"
        message += f"   • ❌ Ошибок: {len(results['failed'])}\n"

        return message

    def _add_successful_hosts(
        self,
        message: str,
        successful_hosts: list[str],
    ) -> str:
        """
        Добавляет в сообщение список успешно обработанных хостов.

        Args:
            message (str):
                Исходный текст сообщения.

            successful_hosts (list[str]):
                Список успешных хостов.

        Returns:
            str:
                Обновленный текст сообщения.

        Notes:
            В сообщение добавляется не более 15 хостов.
        """
        if not successful_hosts:
            return message

        message += f"\n✅ <b>Успешные хосты ({len(successful_hosts)}):</b>\n"

        for host in successful_hosts[:MAX_HOSTS]:
            message += f"   • {host}\n"

        remaining_hosts: int = len(successful_hosts) - MAX_HOSTS

        if remaining_hosts > 0:
            message += f"   • ... и {remaining_hosts} других\n"

        return message

    def _add_changed_hosts(
        self,
        message: str,
        changed_hosts: list[str],
    ) -> str:
        """
        Добавляет в сообщение список хостов с изменениями.

        Args:
            message (str):
                Исходный текст сообщения.

            changed_hosts (list[str]):
                Список хостов, в которых обнаружены изменения.

        Returns:
            str:
                Обновленный текст сообщения.

        Notes:
            В сообщение добавляется не более 15 хостов.
        """
        if not changed_hosts:
            return message

        message += f"\n🔄 <b>Хосты с изменениями ({len(changed_hosts)}):</b>\n"

        for host in changed_hosts[:MAX_HOSTS]:
            message += f"   • {host}\n"

        remaining_hosts: int = len(changed_hosts) - MAX_HOSTS

        if remaining_hosts > 0:
            message += f"   • ... и {remaining_hosts} других\n"

        return message

    def _add_failed_hosts(
        self,
        message: str,
        failed_hosts: list[FailedHost],
    ) -> str:
        """
        Добавляет в сообщение информацию об ошибках обработки хостов.

        Args:
            message (str):
                Исходный текст сообщения.

            failed_hosts (list[FailedHost]):
                Список структурированных ошибок обработки хостов.

        Returns:
            str:
                Обновленный текст сообщения.

        Notes:
            - В сообщение добавляется не более 10 ошибок.
            - Длинные сообщения об ошибках сокращаются.
        """
        if not failed_hosts:
            return message

        message += f"\n❌ <b>Ошибки ({len(failed_hosts)}):</b>\n"

        for failed in failed_hosts[:MAX_FAILED_HOSTS]:
            # fmt: off
            error_short: str = (
                failed["error"][:MAX_ERROR_LENGTH] + "..."
                if len(failed["error"]) > MAX_ERROR_LENGTH
                else failed["error"]
            )
            # fmt: on

            message += f"   • {failed['hostname']}: {error_short}\n"

        remaining_hosts: int = len(failed_hosts) - MAX_FAILED_HOSTS

        if remaining_hosts > 0:
            message += f"   • ... и {remaining_hosts} других\n"

        return message

    def _add_timestamp(self, message: str) -> str:
        """
        Добавляет временную метку в итоговое сообщение.

        Время форматируется в виде:
        `YYYY-MM-DD HH:MM:SS`.

        Args:
            message (str):
                Исходный текст сообщения.

        Returns:
            str:
                Сообщение с добавленной временной меткой.
        """
        timestamp: str = datetime.now().strftime(
            TIMESTAMP_FORMAT,
        )
        message += f"\n⏰ <i>Дата выполнения: {timestamp}</i>"
        return message
