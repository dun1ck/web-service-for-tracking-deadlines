"""Антивирусная политика проверки файлов и глубокая инспекция архивов (п. 4.11.3, 4.11.5 ТЗ).

Реализует:
- Валидацию расширений (белый и чёрный списки, запрет исполняемых файлов).
- Лимит размера загружаемого файла (50 МБ по умолчанию).
- Сигнатурное сканирование (EICAR-тест, заголовки PE/ELF/Mach-O).
- Глубокую проверку ZIP / TAR / TAR.GZ архивов:
  - защита от zip-бомб (лимит распакованного размера 200 МБ + контроль коэффициента сжатия),
  - защита от Path Traversal (Zip Slip),
  - контроль глубины вложенности архивов (не более 2 уровней),
  - рекурсивная проверка каждого файла внутри архива.
"""

from __future__ import annotations

import hashlib
import io
import os
import tarfile
import zipfile
from dataclasses import dataclass

from app.core.config import settings

# Стандартная тестовая сигнатура антивируса EICAR
EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

# Магические байты исполняемых бинарников (Windows PE, Linux ELF, macOS Mach-O)
EXECUTABLE_MAGICS = (
    b"MZ",                  # Windows PE / DOS executable (.exe, .dll)
    b"\x7fELF",             # Linux ELF executable
    b"\xfe\xed\xfa\xce",    # Mach-O 32-bit
    b"\xfe\xed\xfa\xcf",    # Mach-O 64-bit
    b"\xca\xfe\xba\xbe",    # Mach-O Universal / Java class
)

FORBIDDEN_EXTENSIONS = {
    ".exe", ".bat", ".cmd", ".com", ".scr", ".msi", ".msp", ".vbs", ".vbe",
    ".js", ".jse", ".ps1", ".psm1", ".sh", ".bash", ".dll", ".sys", ".drv",
    ".pif", ".hta", ".jar", ".apk", ".dmg", ".pkg", ".deb", ".rpm", ".reg",
    ".lnk", ".cpl", ".ocx", ".wsf", ".wsh",
}

ALLOWED_EXTENSIONS = {
    # Документы и презентации
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp",
    ".txt", ".md", ".rtf", ".csv",
    # Изображения и схемы
    ".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".bmp",
    # Исходный код и данные
    ".py", ".c", ".cpp", ".h", ".hpp", ".java", ".cs", ".go", ".rs", ".ts", ".tsx", ".jsx",
    ".html", ".css", ".sql", ".json", ".xml", ".yaml", ".yml", ".toml", ".ini",
    # Архивы
    ".zip", ".tar", ".gz", ".tgz",
}

ARCHIVE_EXTENSIONS = {".zip", ".tar", ".gz", ".tgz"}

MAX_COMPRESSION_RATIO = 100.0


class FileSecurityError(Exception):
    """Исключение при нарушении политики безопасности загружаемого файла."""

    def __init__(self, code: str, message: str, *, antivirus_status: str = "REJECTED") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.antivirus_status = antivirus_status


@dataclass
class InspectionResult:
    extension: str
    size_bytes: int
    sha256_checksum: str
    is_archive: bool
    unpacked_size_bytes: int | None
    archive_nesting_level: int
    antivirus_status: str = "CLEAN"


def _extract_extension(filename: str) -> str:
    lower = filename.strip().lower()
    if lower.endswith(".tar.gz"):
        return ".tgz"
    _, ext = os.path.splitext(lower)
    return ext


def _is_unsafe_archive_member_path(member_name: str) -> bool:
    """Защита от Path Traversal (Zip Slip): запрет `..` и абсолютных путей."""
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("~"):
        return True
    # Windows drive letter (e.g. C:/...)
    if len(normalized) >= 2 and normalized[1] == ":":
        return True
    parts = [p for p in normalized.split("/") if p]
    return ".." in parts


def _scan_payload_bytes(data: bytes, filename: str) -> None:
    """Сигнатурная проверка содержимого файла (EICAR и исполняемые бинарники)."""
    if EICAR_SIGNATURE in data:
        raise FileSecurityError(
            "VIRUS_DETECTED",
            f"Обнаружена вредоносная сигнатура (EICAR) в файле «{filename}»",
            antivirus_status="INFECTED",
        )
    for magic in EXECUTABLE_MAGICS:
        if data.startswith(magic):
            raise FileSecurityError(
                "EXECUTABLE_DETECTED",
                f"Файл «{filename}» содержит сигнатуру исполняемого бинарного файла и заблокирован",
                antivirus_status="INFECTED",
            )


def _check_archive_zip(
    data: bytes,
    *,
    current_level: int,
    max_nesting: int,
    max_unpacked_bytes: int,
    accumulated_unpacked: list[int],
) -> int:
    """Рекурсивно проверяет ZIP-архив. Возвращает максимальную глубину вложенности."""
    if current_level > max_nesting:
        raise FileSecurityError(
            "ARCHIVE_NESTING_EXCEEDED",
            f"Превышена допустимая глубина вложенности архивов (максимум {max_nesting} уровня)",
        )

    max_depth_seen = current_level
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise FileSecurityError("CORRUPTED_ARCHIVE", "ZIP-архив повреждён или имеет неверный формат") from exc

    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue

            member_name = info.filename
            if _is_unsafe_archive_member_path(member_name):
                raise FileSecurityError(
                    "ARCHIVE_PATH_TRAVERSAL",
                    f"Небезопасный путь внутри архива: «{member_name}»",
                )

            ext = _extract_extension(member_name)
            if ext in FORBIDDEN_EXTENSIONS:
                raise FileSecurityError(
                    "FORBIDDEN_FILE_IN_ARCHIVE",
                    f"Внутри архива обнаружен запрещённый файл «{member_name}» ({ext})",
                    antivirus_status="INFECTED",
                )

            # Проверка коэффициента сжатия (защита от zip-бомбы до распаковки)
            if info.compress_size > 0 and info.file_size > 1024 * 1024:
                ratio = info.file_size / info.compress_size
                if ratio > MAX_COMPRESSION_RATIO:
                    raise FileSecurityError(
                        "ZIP_BOMB_DETECTED",
                        f"Подозрительный коэффициент сжатия ({ratio:.1f}x) для «{member_name}» — возможна zip-бомба",
                        antivirus_status="INFECTED",
                    )

            accumulated_unpacked[0] += info.file_size
            if accumulated_unpacked[0] > max_unpacked_bytes:
                raise FileSecurityError(
                    "ARCHIVE_UNPACKED_LIMIT_EXCEEDED",
                    f"Распакованный размер архива превышает лимит {settings.MAX_ARCHIVE_UNPACKED_SIZE_MB} МБ",
                )

            # Читаем файл внутри архива с жёстким лимитом
            try:
                member_bytes = zf.read(info)
            except RuntimeError as exc:
                raise FileSecurityError(
                    "ENCRYPTED_ARCHIVE_FORBIDDEN",
                    "Зашифрованные (запароленные) архивы запрещены политикой безопасности",
                ) from exc

            if len(member_bytes) != info.file_size:
                # Обновляем фактический размер, если заголовок zip был подделан
                accumulated_unpacked[0] += max(0, len(member_bytes) - info.file_size)
                if accumulated_unpacked[0] > max_unpacked_bytes:
                    raise FileSecurityError(
                        "ARCHIVE_UNPACKED_LIMIT_EXCEEDED",
                        f"Распакованный размер архива превышает лимит {settings.MAX_ARCHIVE_UNPACKED_SIZE_MB} МБ",
                    )

            _scan_payload_bytes(member_bytes, member_name)

            # Рекурсивная проверка вложенного архива
            if ext in ARCHIVE_EXTENSIONS:
                nested_depth = _inspect_archive_bytes(
                    member_bytes,
                    ext,
                    current_level=current_level + 1,
                    max_nesting=max_nesting,
                    max_unpacked_bytes=max_unpacked_bytes,
                    accumulated_unpacked=accumulated_unpacked,
                )
                max_depth_seen = max(max_depth_seen, nested_depth)

    return max_depth_seen


def _check_archive_tar(
    data: bytes,
    *,
    current_level: int,
    max_nesting: int,
    max_unpacked_bytes: int,
    accumulated_unpacked: list[int],
) -> int:
    """Рекурсивно проверяет TAR / TAR.GZ архив."""
    if current_level > max_nesting:
        raise FileSecurityError(
            "ARCHIVE_NESTING_EXCEEDED",
            f"Превышена допустимая глубина вложенности архивов (максимум {max_nesting} уровня)",
        )

    max_depth_seen = current_level
    try:
        tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
    except tarfile.TarError as exc:
        raise FileSecurityError("CORRUPTED_ARCHIVE", "TAR-архив повреждён или имеет неверный формат") from exc

    with tf:
        for member in tf.getmembers():
            if member.isdir():
                continue
            if member.issym() or member.islnk():
                raise FileSecurityError(
                    "ARCHIVE_SYMLINK_FORBIDDEN",
                    f"Символические ссылки внутри архива запрещены («{member.name}»)",
                )
            if _is_unsafe_archive_member_path(member.name):
                raise FileSecurityError(
                    "ARCHIVE_PATH_TRAVERSAL",
                    f"Небезопасный путь внутри архива: «{member.name}»",
                )

            ext = _extract_extension(member.name)
            if ext in FORBIDDEN_EXTENSIONS:
                raise FileSecurityError(
                    "FORBIDDEN_FILE_IN_ARCHIVE",
                    f"Внутри архива обнаружен запрещённый файл «{member.name}» ({ext})",
                    antivirus_status="INFECTED",
                )

            accumulated_unpacked[0] += member.size
            if accumulated_unpacked[0] > max_unpacked_bytes:
                raise FileSecurityError(
                    "ARCHIVE_UNPACKED_LIMIT_EXCEEDED",
                    f"Распакованный размер архива превышает лимит {settings.MAX_ARCHIVE_UNPACKED_SIZE_MB} МБ",
                )

            extracted = tf.extractfile(member)
            if extracted is None:
                continue
            member_bytes = extracted.read()
            _scan_payload_bytes(member_bytes, member.name)

            if ext in ARCHIVE_EXTENSIONS:
                nested_depth = _inspect_archive_bytes(
                    member_bytes,
                    ext,
                    current_level=current_level + 1,
                    max_nesting=max_nesting,
                    max_unpacked_bytes=max_unpacked_bytes,
                    accumulated_unpacked=accumulated_unpacked,
                )
                max_depth_seen = max(max_depth_seen, nested_depth)

    return max_depth_seen


def _inspect_archive_bytes(
    data: bytes,
    ext: str,
    *,
    current_level: int,
    max_nesting: int,
    max_unpacked_bytes: int,
    accumulated_unpacked: list[int],
) -> int:
    if ext == ".zip":
        return _check_archive_zip(
            data,
            current_level=current_level,
            max_nesting=max_nesting,
            max_unpacked_bytes=max_unpacked_bytes,
            accumulated_unpacked=accumulated_unpacked,
        )
    return _check_archive_tar(
        data,
        current_level=current_level,
        max_nesting=max_nesting,
        max_unpacked_bytes=max_unpacked_bytes,
        accumulated_unpacked=accumulated_unpacked,
    )


def inspect_uploaded_file(filename: str, data: bytes) -> InspectionResult:
    """Полная проверка загружаемого файла перед сохранением в хранилище."""
    if not filename or not filename.strip():
        raise FileSecurityError("EMPTY_FILENAME", "Имя файла не указано")

    size_bytes = len(data)
    if size_bytes == 0:
        raise FileSecurityError("EMPTY_FILE", "Нельзя загрузить пустой файл (0 байт)")

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if size_bytes > max_bytes:
        raise FileSecurityError(
            "FILE_TOO_LARGE",
            f"Размер файла превышает допустимый предел {settings.MAX_UPLOAD_SIZE_MB} МБ",
        )

    ext = _extract_extension(filename)
    if ext in FORBIDDEN_EXTENSIONS:
        raise FileSecurityError(
            "FORBIDDEN_EXTENSION",
            f"Загрузка исполняемых и системных файлов ({ext}) запрещена политикой безопасности",
            antivirus_status="INFECTED",
        )

    if ext not in ALLOWED_EXTENSIONS:
        raise FileSecurityError(
            "UNSUPPORTED_EXTENSION",
            f"Расширение «{ext or 'без расширения'}» не входит в список разрешённых форматов",
        )

    # Сканируем сам файл на EICAR / исполняемые заголовки
    _scan_payload_bytes(data, filename)

    is_archive = ext in ARCHIVE_EXTENSIONS
    unpacked_size_bytes: int | None = None
    nesting_level = 0

    if is_archive:
        max_unpacked_bytes = settings.MAX_ARCHIVE_UNPACKED_SIZE_MB * 1024 * 1024
        accumulated = [0]
        nesting_level = _inspect_archive_bytes(
            data,
            ext,
            current_level=1,
            max_nesting=settings.MAX_ARCHIVE_NESTING_LEVEL,
            max_unpacked_bytes=max_unpacked_bytes,
            accumulated_unpacked=accumulated,
        )
        unpacked_size_bytes = accumulated[0]

    sha256_hex = hashlib.sha256(data).hexdigest()

    return InspectionResult(
        extension=ext.lstrip(".")[:15],
        size_bytes=size_bytes,
        sha256_checksum=sha256_hex,
        is_archive=is_archive,
        unpacked_size_bytes=unpacked_size_bytes,
        archive_nesting_level=nesting_level,
        antivirus_status="CLEAN",
    )
