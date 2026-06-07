"""
Модуль потокобезопасного логирования.

Предоставляет централизованную настройку системы логирования
и вспомогательную функцию `safe_log` для безопасной записи логов
из многопоточной среды.

Основные возможности:
- настройка глобального форматирования логов;
- поддержка уровней INFO, WARNING и ERROR;
- потокобезопасная запись сообщений через `threading.Lock`;
- подавление избыточных логов от `paramiko.transport`;
- единый интерфейс логирования для всего приложения.

Модуль используется для:
- логирования операций резервного копирования;
- записи ошибок сетевых подключений;
- отображения статуса Git-операций;
- логирования Telegram-уведомлений;
- диагностики выполнения приложения.

Functions:
    safe_log:
        Потокобезопасная запись сообщений в лог.

Globals:
    logger:
        Экземпляр стандартного Python logger для текущего модуля.

    log_lock:
        Блокировка для синхронизации записи логов между потоками.

Notes:
    - Используется стандартный модуль `logging`.
    - Формат логов включает дату, время, уровень и сообщение.
    - Логи `paramiko.transport` понижены до уровня WARNING
      для уменьшения количества служебных сообщений.
    - Все операции логирования выполняются синхронно.

Example:
    >>> safe_log("info", "Приложение успешно запущено")
    >>> safe_log("warning", "Повторная попытка подключения")
    >>> safe_log("error", "Ошибка выполнения операции")
"""

import logging
from threading import Lock
from typing import Literal

# INFO: Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# INFO: Отключаем логгирование модуля transport для paramiko
logging.getLogger("paramiko.transport").setLevel(logging.WARNING)

# INFO: Блокировка для потокобезопасного логирования
log_lock = Lock()


def safe_log(level: Literal["info", "error", "warning"], message: str) -> None:
    """
    Потокобезопасное логирование сообщений с указанным уровнем.

    Функция использует блокировку (lock) для предотвращения состояний гонки
    при одновременной записи в лог из нескольких потоков.

    Args:
        level: Уровень логирования. Допустимые значения:
            - "info" - информационное сообщение
            - "error" - сообщение об ошибке
            - "warning" - предупреждение
        message: Текст сообщения для записи в лог.

    Returns:
        None: Функция ничего не возвращает.

    Raises:
        ValueError: Если передан неподдерживаемый уровень логирования.

    Example:
        >>> safe_log("info", "Сервер успешно запущен")
        >>> safe_log("error", "Не удалось подключиться к базе данных")
    """
    with log_lock:
        if level == "info":
            logger.info(message)
        elif level == "error":
            logger.error(message)
        elif level == "warning":
            logger.warning(message)
        else:
            raise ValueError(f"Неподдерживаемый уровень логирования: {level}")
