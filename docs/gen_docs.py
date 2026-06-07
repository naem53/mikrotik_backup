"""Генерация документации из докстрингов и сборка README.md."""

import subprocess
from pathlib import Path


def build() -> None:
    """Генерирует документацию из докстрингов и собирает итоговый README.md."""
    # 1. Запуск генератора
    venv_path = Path(".venv") / "bin" / "pydoc-markdown"
    if not venv_path.exists():
        raise RuntimeError("pydoc-markdown not found")

    # Передаем Literal строку напрямую
    subprocess.run([".venv/bin/pydoc-markdown"], check=True)

    # 2. Пути к файлам
    template_path: Path = Path("docs/README.template.md")
    temp_api_path: Path = Path("docs/README.tmp.md")
    output_path: Path = Path("README.md")

    # 3. Чтение контента (явная кодировка важна для кроссплатформенности)
    template_content: str = template_path.read_text(encoding="utf-8")
    docs_content: str = temp_api_path.read_text(encoding="utf-8")

    # 4. Склейка
    marker: str = "<!-- AUTO_DOCS -->\n<!-- /AUTO_DOCS -->"
    final_readme: str = template_content.replace(marker, docs_content)

    # 5. Запись результата и удаление временного файла
    output_path.write_text(final_readme, encoding="utf-8")
    temp_api_path.unlink(missing_ok=True)  # Безопасное удаление, даже если файла нет

    print("✅ README.md успешно собран!")


def main() -> None:
    """Точка входа для запуска сборки документации."""
    build()


if __name__ == "__main__":
    main()
