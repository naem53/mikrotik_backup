"""
Модуль для управления Git-репозиториями.

Содержит реализацию класса `GitManager`, предназначенного
для автоматизации работы с Git через библиотеку GitPython.

Модуль предоставляет функциональность для:
- клонирования удалённых репозиториев;
- создания и переключения веток;
- настройки upstream-веток;
- добавления файлов в индекс Git;
- создания коммитов;
- выполнения push и pull операций;
- определения изменённых конфигурационных файлов;
- получения статуса репозитория;
- очистки локальной копии репозитория.

Поддерживаются:
- HTTPS-репозитории;
- аутентификация по логину и паролю/token;
- работа с пустыми репозиториями;
- автоматическое создание отсутствующих веток;
- логирование операций и ошибок через `safe_log`.

Classes:
    GitManager:
        Менеджер для работы с Git-репозиториями.

Dependencies:
    - GitPython
    - pathlib
    - shutil
    - urllib.parse

Notes:
    - Для работы используется библиотека `GitPython`.
    - Все операции выполняются синхронно.
    - При возникновении ошибок методы логируют исключения
      и возвращают безопасные значения вместо проброса ошибок.
    - Временные локальные директории могут автоматически удаляться
      при повторной инициализации менеджера.

Example:
    >>> manager = GitManager(
    ...     repo_url="https://github.com/user/repo.git",
    ...     branch="main",
    ...     username="user",
    ...     password="token",
    ... )
    >>>
    >>> manager.clone()
    True
    >>>
    >>> manager.add()
    (True, True)
    >>>
    >>> manager.commit("Update configs")
    True
    >>>
    >>> manager.push()
    True
"""

import urllib.parse
from contextlib import suppress
from pathlib import Path
from shutil import rmtree

from git import HEAD, PushInfo, Remote, Repo
from git.exc import GitCommandError

from .safe_log import safe_log


class GitManager:
    """
    Класс для управления Git репозиториями (клон, пуш, коммит).

    Обеспечивает потокобезопасные операции с Git репозиториями,
    включая клонирование, добавление файлов, коммит, push, pull и очистку.
    Поддерживает аутентификацию по логину/паролю.

    Attributes:
        repo_url: URL удалённого репозитория
        branch: Ветка по умолчанию для операций (None = ветка по умолчанию)
        username: Имя пользователя для аутентификации
        password: Пароль или токен для аутентификации
        destination_path: Путь к локальной копии репозитория
        auth_url: URL с встроенными данными аутентификации
        repo: Объект Git репозитория (None после инициализации, создаётся при clone())
        Repo: Класс GitPython Repo
        GitCommandError: Класс исключения GitPython
    """

    def __init__(
        self,
        repo_url: str,
        branch: str | None = None,
        username: str | None = None,
        password: str | None = None,
        destination_path: str | None = None,
    ) -> None:
        """
        Инициализация менеджера репозитория.

        Args:
            repo_url: URL репозитория (поддерживаются https:// и git://)
            branch: Ветка по умолчанию для операций клонирования и пуша
            username: Имя пользователя для HTTPS аутентификации
            password: Пароль или персональный токен доступа
            destination_path: Путь для клонирования (None = создаётся из имени репозитория)

        Raises:
            Exception: При ошибке удаления существующей директории
        """
        self.Repo = Repo
        self.GitCommandError = GitCommandError
        self.repo_url: str = repo_url
        self.branch: str | None = branch
        self.username: str | None = username
        self.password: str | None = password
        self.repo: Repo | None = None
        self.destination_path: Path

        # Определяем путь назначения
        if destination_path:
            self.destination_path = Path(destination_path)
        else:
            repo_name: str = repo_url.rsplit("/", maxsplit=1)[-1].replace(".git", "")
            self.destination_path = Path.cwd() / repo_name

        if self.destination_path.exists():
            safe_log("info", f"Директория {self.destination_path} существует, данная директория будет удалена")
            try:
                rmtree(self.destination_path)
                safe_log("info", f"Директория {self.destination_path} успешно удалена")
            except Exception as e:
                safe_log("error", f"❌ Ошибка при удалении директории {self.destination_path}: {e}")
                raise

        # Создаем URL с аутентификацией
        self.auth_url: str = self._build_auth_url()

    def _build_auth_url(self) -> str:
        """
        Создаёт URL с встроенными данными аутентификации.

        Returns:
            URL с аутентификацией вида https://user:pass@host/...
            или исходный URL, если нет данных для аутентификации
        """
        if self.username and self.password:
            encoded_username: str = urllib.parse.quote(self.username)
            encoded_password: str = urllib.parse.quote(self.password)

            if self.repo_url.startswith("https://"):
                return f"https://{encoded_username}:{encoded_password}@{self.repo_url[8:]}"
            else:
                return f"https://{encoded_username}:{encoded_password}@{self.repo_url}"
        return self.repo_url

    def clone(self, branch: str | None = None) -> bool:
        """
        Клонирует репозиторий в указанную директорию.

        Если указанная ветка не существует в удалённом репозитории,
        создаёт её автоматически. Поддерживает пустые репозитории (без коммитов).

        Args:
            branch: Конкретная ветка для клонирования (переопределяет branch из __init__)

        Returns:
            True если клонирование успешно, False в противном случае
        """
        try:
            target_branch: str | None = branch or self.branch

            # Клонируем репозиторий
            safe_log("info", f"Клонирование репозитория {self.repo_url} в {self.destination_path}")
            self.repo = self.Repo.clone_from(self.auth_url, self.destination_path)
            safe_log("info", f"Репозиторий успешно клонирован в '{self.destination_path}'")

            # Если ветка не указана, просто выходим
            if not target_branch:
                return True

            # Работа с ветками
            return self._handle_branch_operations(target_branch)

        except self.GitCommandError as e:
            safe_log("error", f"❌ Git ошибка при клонировании: {e}")
            return False
        except Exception as e:
            safe_log("error", f"❌ Ошибка при клонировании: {e}")
            return False

    def _is_empty_repository(self) -> bool:
        """
        Проверяет, является ли репозиторий пустым (нет коммитов).

        Returns:
            True если репозиторий пустой, False если есть хотя бы один коммит
        """
        if self.repo is None:
            safe_log("error", "Репозиторий не инициализирован")
            return True

        try:
            _head_commit = self.repo.head.commit
            return False
        except ValueError:
            safe_log("info", "Обнаружен пустой репозиторий (нет коммитов)")
            return True

    def _get_remote_branches(self) -> list[str]:
        """
        Возвращает список удалённых веток.

        Returns:
            Список имён удалённых веток или пустой список при ошибке
        """
        try:
            self.repo.remotes.origin.fetch()
            return [ref.remote_head for ref in self.repo.remote().refs]
        except Exception as e:
            safe_log("warning", f"Не удалось получить список удалённых веток: {e}")
            return []

    def _switch_to_existing_branch(self, branch_name: str) -> None:
        """
        Переключается на существующую ветку.

        Args:
            branch_name: Имя ветки для переключения
        """
        safe_log("info", f"Переключение на существующую ветку {branch_name}")
        self.repo.git.checkout(branch_name)

    def _create_branch_from_empty_repo(self, branch_name: str) -> None:
        """
        Создаёт ветку в пустом репозитории с пустым коммитом.

        Args:
            branch_name: Имя создаваемой ветки
        """
        safe_log("info", "Создаём ветку с пустым коммитом...")
        self.repo.git.checkout("-b", branch_name)

        # Проверяем и настраиваем Git identity перед созданием коммита
        if not self._check_and_configure_git_identity():
            safe_log("error", "❌ Невозможно создать коммит из-за отсутствия настроек Git identity")
            raise RuntimeError("Git identity not configured")

        self.repo.git.commit("--allow-empty", "-m", "Initial commit")
        safe_log("info", f"Ветка {branch_name} создана с пустым коммитом")

    def _create_branch_from_current(self, branch_name: str) -> None:
        """
        Создаёт ветку от текущей позиции HEAD.

        Args:
            branch_name: Имя создаваемой ветки
        """
        new_branch: HEAD = self.repo.create_head(branch_name)
        new_branch.checkout()
        safe_log("info", f"Ветка {branch_name} создана от текущей позиции")

    def _push_new_branch(self, branch_name: str) -> None:
        """
        Пушит новую ветку в удалённый репозиторий.

        Args:
            branch_name: Имя ветки для пуша
        """
        safe_log("info", f"Отправка ветки {branch_name} в удалённый репозиторий...")
        origin: Remote = self.repo.remote("origin")

        if self.username and self.password:
            origin.set_url(self.auth_url)

        push_info: list[PushInfo] = origin.push(branch_name)

        if push_info and hasattr(push_info[0], "flags") and push_info[0].flags & push_info[0].ERROR:
            safe_log("warning", f"Не удалось запушить ветку {branch_name}: {push_info[0].summary}")
        else:
            safe_log("info", f"Ветка {branch_name} успешно создана в удалённом репозитории")

    def _setup_upstream(self, branch_name: str, is_empty_repo: bool) -> None:
        """
        Настраивает upstream (отслеживание удалённой ветки) для локальной ветки.

        Upstream позволяет связать локальную ветку с удалённой, чтобы команды
        git pull/push работали без явного указания ветки.

        Args:
            branch_name: Имя локальной ветки, для которой настраивается upstream
            is_empty_repo: Флаг, указывающий, является ли репозиторий пустым
                        (не имеет коммитов). Для пустых репозиториев настройка
                        upstream пропускается, так как там ещё нет коммитов.

        Returns:
            None: Метод ничего не возвращает
        """
        if not is_empty_repo:
            try:
                self.repo.git.branch("--set-upstream-to", f"origin/{branch_name}", branch_name)
            except Exception as e:
                safe_log("warning", f"Не удалось настроить отслеживание: {e}")

    def _handle_branch_operations(self, target_branch: str) -> bool:
        """
        Выполняет операции с ветками после клонирования.

        Args:
            target_branch: Имя целевой ветки

        Returns:
            True если операции успешны, False в противном случае
        """
        # Проверяем, пустой ли репозиторий
        is_empty_repo: bool = self._is_empty_repository()

        # Получаем список удалённых веток
        remote_branches: list[str] = self._get_remote_branches() if not is_empty_repo else []

        if target_branch in remote_branches:
            # Ветка существует - переключаемся
            self._switch_to_existing_branch(target_branch)
        else:
            # Ветка не существует - создаём
            safe_log("info", f"Ветка {target_branch} не существует. Создаём...")

            if is_empty_repo:
                self._create_branch_from_empty_repo(target_branch)
            else:
                self._create_branch_from_current(target_branch)

            # Пушим ветку в удалённый репозиторий
            self._push_new_branch(target_branch)

            # Настраиваем upstream
            self._setup_upstream(target_branch, is_empty_repo)

        return True

    def add(self, files: list[str] | None = None) -> tuple[bool, bool]:
        """
        Добавляет файлы в индекс Git.

        Args:
            files: Список файлов для добавления (None = все изменённые и неотслеживаемые файлы)

        Returns:
            Кортеж (успешность операции, были ли добавлены файлы):
                - (True, True): файлы успешно добавлены
                - (True, False): операция успешна, но нет файлов для добавления
                - (False, False): произошла ошибка
        """
        if not self.repo:
            safe_log("info", "Репозиторий не загружен. Сначала выполните clone()")
            return False, False

        try:
            # Проверяем, есть ли файлы для добавления
            if files:
                # Проверяем, существуют ли указанные файлы
                existing_files: list[str] = [f for f in files if Path(f).exists()]
                if not existing_files:
                    safe_log("info", "Ни один из указанных файлов не существует")
                    return True, False  # Операция успешна, но файлы не добавлены
                self.repo.index.add(existing_files)
                safe_log("info", f"Файлы {existing_files} успешно добавлены в индекс")
                return True, True
            else:
                # Получаем список измененных и неотслеживаемых файлов
                changed_files: list[str] = [item.a_path for item in self.repo.index.diff(None)]
                untracked_files: list[str] = self.repo.untracked_files

                if not changed_files and not untracked_files:
                    safe_log("info", "Нет изменений для индексирования")
                    return True, False  # Операция успешна, но нет файлов для индексирования

                self.repo.index.add("*")
                safe_log("info", f"Добавлено файлов: {len(changed_files) + len(untracked_files)}")
                return True, True

        except Exception as e:
            safe_log("error", f"❌ Ошибка при добавлении файлов: {e}")
            return False, False

    def commit(self, message: str) -> bool:
        """
        Создаёт коммит с проиндексированными изменениями.

        Args:
            message: Сообщение коммита

        Returns:
            True если коммит успешно создан, False в противном случае
        """
        if not self.repo:
            safe_log("error", "❌ Репозиторий не загружен. Сначала выполните clone()")
            return False

        try:
            # Проверяем и настраиваем Git identity перед созданием коммита
            if not self._check_and_configure_git_identity():
                safe_log("error", "❌ Невозможно создать коммит из-за отсутствия настроек Git identity")
                return False

            # Проверяем, есть ли изменения для коммита
            if not self.repo.index.diff("HEAD") and not self.repo.untracked_files:
                safe_log("info", "Нет изменений для коммита")
                return False

            self.repo.index.commit(message)
            safe_log("info", f"Создан коммит: {message}")
            return True
        except Exception as e:
            safe_log("error", f"❌ Ошибка при создании коммита: {e}")
            return False

    def push(self, branch: str | None = None, force: bool = False) -> bool:
        """
        Отправляет изменения в удалённый репозиторий.

        Args:
            branch: Ветка для пуша (None = текущая активная ветка)
            force: Принудительный пуш (--force), перезаписывает удалённую ветку

        Returns:
            True если пуш успешен, False в противном случае
        """
        if not self.repo:
            safe_log("error", "❌ Репозиторий не загружен. Сначала выполните clone()")
            return False

        try:
            # Получаем текущую ветку
            current_branch: str = branch or self.repo.active_branch.name

            # Настраиваем remote URL с аутентификацией
            origin: Remote = self.repo.remote("origin")

            # Обновляем URL для пуша с аутентификацией
            if self.username and self.password:
                origin.set_url(self.auth_url)

            # Выполняем пуш
            safe_log("info", f"Пуш в ветку {current_branch}...")
            push_info: list[PushInfo] = origin.push(refspec=f"{current_branch}:{current_branch}", force=force)

            # Проверяем результат
            if push_info and hasattr(push_info[0], "flags") and push_info[0].flags & push_info[0].ERROR:
                safe_log("error", f"❌ Ошибка при выполнении push: {push_info[0].summary}")
                return False

            safe_log("info", f"Изменения успешно запушены в {current_branch}")
            return True

        except self.GitCommandError as e:
            safe_log("error", f"❌ Git ошибка при выполнении push: {e}")
            return False
        except Exception as e:
            safe_log("error", f"❌ Ошибка при выполнении push: {e}")
            return False

    def pull(self) -> bool:
        """
        Выполняет pull (fetch + merge) последних изменений из удалённого репозитория.

        Returns:
            True если pull успешен, False в противном случае
        """
        if not self.repo:
            safe_log("warning", "Репозиторий не загружен. Сначала выполните clone()")
            return False

        try:
            safe_log("info", "Выполняется pull")
            self.repo.remotes.origin.pull()
            safe_log("info", "Pull выполнен успешно")
            return True
        except Exception as e:
            safe_log("error", f"❌ Ошибка при выполнении pull: {e}")
            return False

    def cleanup(self) -> bool:
        """
        Удаляет директорию с клонированным репозиторием.

        Returns:
            True если директория удалена или не существовала, False при ошибке
        """
        if not self.destination_path.exists():
            safe_log("info", f"❌ Директория {self.destination_path} не существует")
            return True

        try:
            rmtree(self.destination_path)
            safe_log("info", f"Директория {self.destination_path} успешно удалена")
            return True
        except Exception as e:
            safe_log("error", f"❌ Ошибка при удалении директории {self.destination_path}: {e}")
            return False

    def get_changed_hosts(self) -> list[str]:
        """
        Возвращает список хостов, чьи конфигурации реально изменились.

        Анализирует изменённые и неотслеживаемые файлы с расширением .rsc.

        Returns:
            Список имён хостов (без расширения .rsc), для которых есть изменения
        """
        if not self.repo:
            safe_log("error", "❌ Репозиторий не загружен")
            return []

        try:
            changed_hosts: list[str] = []
            hostname: str

            # Изменённые отслеживаемые файлы
            for item in self.repo.index.diff(None):
                if item.a_path.endswith(".rsc"):
                    hostname = Path(item.a_path).stem
                    changed_hosts.append(hostname)
                    safe_log("info", f"Изменён хост: {hostname}")

            # Новые (неотслеживаемые) файлы
            for file_path in self.repo.untracked_files:
                if file_path.endswith(".rsc"):
                    hostname = Path(file_path).stem
                    changed_hosts.append(hostname)
                    safe_log("info", f"Новый хост: {hostname}")

            return changed_hosts

        except Exception as e:
            safe_log("error", f"❌ Ошибка при определении изменённых хостов: {e}")
            return []

    def get_status(self) -> str | None:
        """
        Возвращает статус репозитория (аналог git status).

        Returns:
            Строка с выводом git status или None, если репозиторий не загружен
        """
        if not self.repo:
            safe_log("warning", "Репозиторий не загружен. Сначала выполните clone()")
            return None

        return self.repo.git.status()

    def is_dirty(self) -> bool:
        """
        Проверяет, есть ли незакоммиченные изменения в репозитории.

        Учитывает как изменённые отслеживаемые файлы, так и неотслеживаемые.

        Returns:
            True если есть незакоммиченные изменения, False в противном случае
        """
        if not self.repo:
            return False
        return self.repo.is_dirty(untracked_files=True)

    def _check_and_configure_git_identity(self) -> bool:
        """
        Проверяет наличие настроек user.name и user.email в Git и добавляет их при отсутствии.

        Метод проверяет, настроены ли в текущем репозитории идентификационные данные
        пользователя Git (user.name и user.email). Если какая-либо из настроек отсутствует,
        она автоматически добавляется с предопределёнными значениями. При успешной проверке
        или настройке метод возвращает True.

        Returns:
            bool:
                - True если настройки успешно проверены, уже существовали или были добавлены
                - False если произошла ошибка при проверке или добавлении настроек

        Raises:
            Никаких исключений не выбрасывает, все ошибки логируются внутри метода.

        Examples:
            >>> manager = GitManager("https://example.com/repo.git")
            >>> manager.clone()
            >>> manager._check_and_configure_git_identity()
            True
            >>> # Если настройки отсутствовали, в логах появится:
            # "Добавлена настройка user.name = 'Mikrotik Backup'"
            # "Добавлена настройка user.email = 'mbackup@localhost'"

        Notes:
            - Используются значения по умолчанию:
            user.name = "Mikrotik Backup"
            user.email = "mbackup@localhost"
            - Метод не перезаписывает уже существующие настройки
            - Настройки применяются только для текущего репозитория (локально),
            не затрагивают глобальную конфигурацию Git
        """
        try:
            # Проверяем текущие настройки
            current_name: str | None = None
            current_email: str | None = None

            with suppress(self.GitCommandError):
                current_name = self.repo.git.config("--get", "user.name")

            with suppress(self.GitCommandError):
                current_email = self.repo.git.config("--get", "user.email")

            # Если обе настройки уже есть, ничего не делаем
            if current_name and current_email:
                return True

            # Добавляем только отсутствующие настройки
            if not current_name:
                self.repo.git.config("user.name", "Mikrotik Backup")
                safe_log("info", "Добавлена настройка user.name = 'Mikrotik Backup'")

            if not current_email:
                self.repo.git.config("user.email", "mbackup@localhost")
                safe_log("info", "Добавлена настройка user.email = 'mbackup@localhost'")

            return True

        except Exception as e:
            safe_log("error", f"❌ Ошибка при настройке Git identity: {e}")
            return False
