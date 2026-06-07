"""Модуль для отправки email-уведомлений о состоянии бэкапов MikroTik.

Содержит класс EmailNotifier, который обеспечивает отправку уведомлений
через SMTP с поддержкой SSL/TLS, формирование сообщений о результатах
бэкапа и гибкую настройку условий для отправки (при ошибках, изменениях
или успешном выполнении).
"""

from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from .config_models import EmailConfig
from .safe_log import safe_log


class EmailNotifier:
    """Класс для отправки email-уведомлений о статусе бэкапов MikroTik."""

    def __init__(self, config: EmailConfig) -> None:
        """Инициализирует уведомитель с заданной конфигурацией.

        Args:
            config: Объект конфигурации email с параметрами подключения и уведомлений.
        """
        self.config: EmailConfig = config

    def send_message(self, subject: str, message: str) -> bool:
        """Отправляет email сообщение через SMTP сервер.

        Args:
            subject: Тема письма.
            message: Текст сообщения в формате plain text.

        Returns:
            True если отправка успешна, False в случае ошибки или если отправка отключена.
        """
        if not self.config.enabled:
            return False

        try:
            msg: MIMEMultipart = MIMEMultipart()
            msg["From"] = self.config.from_email
            msg["To"] = ", ".join(self.config.to_emails)
            msg["Subject"] = subject

            msg.attach(MIMEText(message, "plain", "utf-8"))

            # fmt: off
            smtp_class: type[smtplib.SMTP | smtplib.SMTP_SSL] = (
                smtplib.SMTP_SSL if self.config.use_ssl else smtplib.SMTP
            )
            # fmt: on

            with smtp_class(
                self.config.smtp_host,
                self.config.smtp_port,
                timeout=30,
            ) as server:
                if self.config.use_tls and not self.config.use_ssl:
                    server.starttls()

                server.login(
                    self.config.username,
                    self.config.password,
                )

                server.sendmail(
                    self.config.from_email,
                    self.config.to_emails,
                    msg.as_string(),
                )

            safe_log("info", "Email уведомление успешно отправлено")
            return True

        except Exception as e:
            safe_log("error", f"Ошибка отправки email: {e}")
            return False

    def build_notification_message(
        self,
        results: dict[str, list[Any]],
        changed_hosts: list[str],
    ) -> tuple[str, str]:
        """Формирует тему и текст уведомления на основе результатов бэкапа.

        Args:
            results: Словарь с ключами 'successful' (список успешных хостов),
                'failed' (список словарей с ошибками, где есть 'hostname' и 'error').
            changed_hosts: Список хостов, у которых обнаружены изменения в конфигурации.

        Returns:
            Кортеж (тема письма, текст письма).
        """
        successful: list[str] = results.get("successful", [])
        failed: list[dict[str, str]] = results.get("failed", [])

        has_errors: bool = len(failed) > 0
        has_changes: bool = len(changed_hosts) > 0

        if has_errors:
            subject: str = f"[MikroTik Backup] Ошибки ({len(failed)})"
        elif has_changes:
            subject = f"[MikroTik Backup] Изменения ({len(changed_hosts)})"
        else:
            subject = "[MikroTik Backup] Успешно"

        lines: list[str] = []

        lines.append("MikroTik Backup Report")
        lines.append("=" * 40)
        lines.append("")

        lines.append(f"Успешно: {len(successful)}")
        lines.append(f"Ошибок: {len(failed)}")
        lines.append(f"Изменений: {len(changed_hosts)}")
        lines.append("")

        if successful:
            lines.append("Успешные хосты:")
            lines.extend(f"  - {host}" for host in successful)
            lines.append("")

        if changed_hosts:
            lines.append("Хосты с изменениями:")
            lines.extend(f"  - {host}" for host in changed_hosts)
            lines.append("")

        if failed:
            lines.append("Хосты с ошибками:")
            lines.extend(f"  - {failed_host['hostname']}: {failed_host['error']}" for failed_host in failed)

        return subject, "\n".join(lines)

    def should_notify(
        self,
        results: dict[str, list[Any]],
        changed_hosts: list[str],
    ) -> bool:
        """Определяет, нужно ли отправлять уведомление на основе конфигурации.

        Args:
            results: Словарь с результатами, содержащий ключ 'failed'.
            changed_hosts: Список хостов с изменениями.

        Returns:
            True если уведомление требуется (с учетом настроек notify_on_failure,
            notify_on_changes, notify_on_success), иначе False.
        """
        failed: list[Any] = results.get("failed", [])

        if failed and self.config.notify_on_failure:
            return True

        if changed_hosts and self.config.notify_on_changes:
            return True

        return not failed and not changed_hosts and self.config.notify_on_success

    def send_complete_notification(
        self,
        results: dict[str, list[Any]],
        changed_hosts: list[str],
    ) -> bool:
        """Отправляет полное уведомление о результатах бэкапа.

        Сначала проверяет, нужно ли отправлять уведомление через should_notify(),
        затем формирует сообщение и отправляет его.

        Args:
            results: Словарь с результатами бэкапа (успешные хосты, ошибки и т.д.).
            changed_hosts: Список хостов, где обнаружены изменения.

        Returns:
            True если уведомление было отправлено успешно, False если оно пропущено
            (по настройкам) или произошла ошибка при отправке.
        """
        if not self.should_notify(results, changed_hosts):
            safe_log("info", "Email уведомление пропущено")
            return False

        subject: str
        message: str
        subject, message = self.build_notification_message(
            results,
            changed_hosts,
        )

        return self.send_message(subject, message)
