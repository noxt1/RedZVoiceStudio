"""Безопасная инвентаризация содержимого дистрибутива Auraloom.

Commercial Release Gate не может доверять списку файлов каталога: дистрибутив
уезжает в `app.zip` и `engine.zip` (комплект) или в 7-Zip SFX
`Auraloom-Setup-Beta.exe` (установщик). Поэтому модуль раскрывает контейнеры и
возвращает единый список записей с путями, размерами и доступом к содержимому.

Правила (fail closed):

* ZIP читается безопасно: отвергаются `../`, абсолютные пути, дубликаты,
  шифрованные и symlink-записи, битые архивы;
* вложенные ZIP раскрываются рекурсивно, но не глубже `MAX_DEPTH`;
* суммарный распакованный размер, число записей и размер вложенного архива
  ограничены (защита от ZIP-bomb);
* 7-Zip SFX и PyInstaller onefile тоже контейнеры: если их содержимое не
  удалось прочитать, это фиксируется как проблема, а не как «проверено».

Модуль ничего не распаковывает на диск и не запускает содержимое.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import zipfile

MAX_DEPTH = 3
MAX_ENTRIES = 300_000
MAX_TOTAL_BYTES = 64 * 1024 ** 3
MAX_NESTED_BYTES = 1024 ** 3
HEAD_BYTES = 4096

SEVEN_ZIP_CANDIDATES = (
    r"C:\Program Files\7-Zip\7z.exe",
    r"C:\Program Files (x86)\7-Zip\7z.exe",
)
SEVEN_ZIP_SIGNATURE = b"7z\xbc\xaf\x27\x1c"


class InventoryError(RuntimeError):
    """Контейнер нельзя безопасно прочитать."""


def find_seven_zip() -> str:
    """Путь к 7-Zip или пустая строка. Переменные окружения не читаются."""
    for candidate in SEVEN_ZIP_CANDIDATES:
        if os.path.isfile(candidate):
            return candidate
    return shutil.which("7z") or shutil.which("7za") or ""


class Entry:
    """Одна запись инвентаризации: файл на диске или член контейнера.

    Первые `HEAD_BYTES` читаются один раз — пока архив/файл уже открыт. Иначе
    для 55k членов `engine.zip` сигнатура каждого файла означала бы новое
    открытие 5,5 ГБ архива.
    """

    __slots__ = ("path", "size", "container", "_opener", "_sha", "_head")

    def __init__(self, path, size, container="", opener=None, head=b""):
        self.path = path
        self.size = int(size)
        self.container = container
        self._opener = opener
        self._sha = None
        self._head = head[:HEAD_BYTES]

    @property
    def display(self) -> str:
        return f"{self.container}!/{self.path}" if self.container else self.path

    def head(self, limit: int = HEAD_BYTES) -> bytes:
        if self._head:
            return self._head[:limit]
        if not self._opener:
            return b""
        try:
            with self._opener() as fh:
                self._head = fh.read(HEAD_BYTES)
                return self._head[:limit]
        except Exception:  # noqa: BLE001 - нечитаемое содержимое = пустой head
            return b""

    def sha256(self) -> str:
        if self._sha is None:
            digest = hashlib.sha256()
            if self._opener is None:
                raise InventoryError(f"нет доступа к содержимому: {self.display}")
            with self._opener() as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
            self._sha = digest.hexdigest()
        return self._sha


class Inventory:
    def __init__(self):
        self.entries: list[Entry] = []
        self.problems: list[str] = []
        self.containers: list[str] = []
        self.total_bytes = 0

    def add(self, entry: Entry) -> None:
        if len(self.entries) >= MAX_ENTRIES:
            self.problems.append(
                f"слишком много файлов: больше {MAX_ENTRIES}")
            raise InventoryError("entry limit")
        self.entries.append(entry)
        self.total_bytes += entry.size
        if self.total_bytes > MAX_TOTAL_BYTES:
            self.problems.append(
                f"распакованный размер больше {MAX_TOTAL_BYTES // 1024 ** 3} ГБ")
            raise InventoryError("size limit")

    @property
    def files(self) -> list[Entry]:
        """Только записи «листовые» — не контейнеры."""
        return [e for e in self.entries if not _is_container_name(e.path)]

    def by_path(self) -> dict[str, Entry]:
        return {e.path: e for e in self.entries if not e.container}


def _is_container_name(path: str) -> bool:
    return path.lower().endswith((".zip", ".7z"))


# ---------------------------------------------------------------------------
# Определение контейнеров
# ---------------------------------------------------------------------------
def is_zip(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == b"PK\x03\x04"
    except OSError:
        return False


def is_sfx(path: str) -> bool:
    """7-Zip SFX: PE-заголовок и сигнатура 7z в первых 1 МиБ."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(1024 * 1024)
    except OSError:
        return False
    return SEVEN_ZIP_SIGNATURE in head


def is_pyinstaller_exe(path: str) -> bool:
    """PyInstaller onefile: читается CArchiveReader, если он доступен."""
    return pyinstaller_toc(path) is not None


def pyinstaller_toc(path: str):
    """Список имён внутри PyInstaller-архива или None, если это не он."""
    try:
        from PyInstaller.archive.readers import CArchiveReader  # type: ignore
    except Exception:  # noqa: BLE001 - PyInstaller не установлен
        return None
    try:
        reader = CArchiveReader(path)
        return [str(name) for name in reader.toc]
    except Exception:  # noqa: BLE001 - не PyInstaller-архив
        return None


# ---------------------------------------------------------------------------
# Валидация имён внутри архива
# ---------------------------------------------------------------------------
def validate_member(name: str, info: zipfile.ZipInfo) -> list[str]:
    """Проблемы одной записи ZIP. Пустой список — запись безопасна."""
    problems: list[str] = []
    raw = info.filename
    norm = raw.replace("\\", "/")
    if not norm:
        return [f"пустое имя записи в архиве: {raw!r}"]
    if norm.startswith("/"):
        problems.append(f"абсолютный путь в архиве: {norm}")
    if len(norm) > 1 and norm[1] == ":":
        problems.append(f"путь с диском в архиве: {norm}")
    parts = norm.split("/")
    if any(part == ".." for part in parts):
        problems.append(f"выход из каталога в архиве (../): {norm}")
    if any(part == "" for part in parts[:-1]):
        problems.append(f"пустой сегмент пути в архиве: {norm}")
    if info.flag_bits & 0x1:
        problems.append(f"шифрованная запись архива: {norm}")
    mode = (info.external_attr >> 16) & 0o170000
    if mode == 0o120000:
        problems.append(f"symlink в архиве: {norm}")
    return problems


# ---------------------------------------------------------------------------
# Раскрытие контейнеров
# ---------------------------------------------------------------------------
def _zip_opener(factory, name):
    """Открыть член ZIP по имени, переоткрывая контейнер при каждом чтении."""

    def _open():
        raw = factory()
        try:
            zf = zipfile.ZipFile(raw)
        except Exception:
            raw.close()
            raise
        try:
            fh = zf.open(name)
        except Exception:
            zf.close()
            raw.close()
            raise
        return _ClosingZipFile(fh, zf, raw)

    return _open


class _ClosingZipFile:
    """Поток члена ZIP, закрывающий с собой и архив, и исходный файл."""

    def __init__(self, fh, zf, raw=None):
        self._fh = fh
        self._zf = zf
        self._raw = raw

    def read(self, size=-1):
        return self._fh.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self._fh.close()
        finally:
            self._zf.close()
            if self._raw is not None:
                self._raw.close()
        return False


def _bytes_opener(data: bytes):
    def _open():
        return io.BytesIO(data)

    return _open


def _disk_opener(path: str):
    def _open():
        return open(path, "rb")

    return _open


# Сигнатура нужна только для неопределённых расширений: у .py/.json/.dll/
# .wav/.bin тип уже известен, и читать их ради 4 КиБ незачем.
HEAD_EXTENSIONS = {"", ".dat", ".data", ".raw", ".tensor", ".state",
                   ".params", ".matrix", ".blob", ".cache", ".pack",
                   ".idx", ".kv", ".emb", ".payload", ".resource"}


def _needs_head(name: str) -> bool:
    ext = os.path.splitext(name.rsplit("/", 1)[-1])[1].lower()
    return ext in HEAD_EXTENSIONS


def _member_head(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """Первые байты члена ZIP, пока архив открыт.

    Читаются здесь один раз для всех записей: иначе классификация
    переоткрывала бы 5,5 ГБ `engine.zip` ради каждого члена.
    """
    try:
        with zf.open(info) as fh:
            return fh.read(HEAD_BYTES)
    except Exception:  # noqa: BLE001
        return b""


def _disk_head(path: str) -> bytes:
    if not _needs_head(path):
        return b""
    try:
        with open(path, "rb") as fh:
            return fh.read(HEAD_BYTES)
    except OSError:
        return b""


def _expand_zip(factory, label: str, inv: Inventory, depth: int,
                max_depth: int) -> None:
    inv.containers.append(label)
    try:
        with factory() as raw:
            zf = zipfile.ZipFile(raw)
            infos = zf.infolist()
            seen: dict[str, int] = {}
            for info in infos:
                norm = info.filename.replace("\\", "/")
                for problem in validate_member(info.filename, info):
                    inv.problems.append(f"{label}: {problem}")
                if info.is_dir():
                    continue
                key = norm.rstrip("/").lower()
                seen[key] = seen.get(key, 0) + 1
                if len(inv.entries) >= MAX_ENTRIES - 1:
                    inv.problems.append(
                        f"{label}: больше {MAX_ENTRIES} записей")
                    break
                if norm.lower().endswith((".zip", ".7z")):
                    if depth >= max_depth:
                        inv.problems.append(
                            f"{label}: вложенный архив глубже {max_depth}: "
                            f"{norm}")
                        continue
                    if info.file_size > MAX_NESTED_BYTES:
                        inv.problems.append(
                            f"{label}: вложенный архив слишком велик: {norm}")
                        continue
                    try:
                        data = zf.read(info)
                    except Exception as exc:  # noqa: BLE001
                        inv.problems.append(
                            f"{label}: вложенный архив не читается: "
                            f"{norm} ({exc})")
                        continue
                    if norm.lower().endswith(".zip"):
                        _expand_zip(_bytes_opener(data), f"{label}!/{norm}",
                                    inv, depth + 1, max_depth)
                    else:
                        inv.problems.append(
                            f"{label}: вложенный 7z нельзя проверить без "
                            f"распаковки на диск: {norm}")
                    continue
                try:
                    inv.add(Entry(norm, info.file_size, label,
                                  _zip_opener(factory, info.filename),
                                  _member_head(zf, info)))
                except InventoryError:
                    zf.close()
                    return
            for key, count in seen.items():
                if count > 1:
                    inv.problems.append(
                        f"{label}: дублирующийся путь в архиве: {key} "
                        f"({count} раз)")
            zf.close()
    except zipfile.BadZipFile as exc:
        inv.problems.append(f"{label}: повреждённый ZIP: {exc}")
    except InventoryError:
        pass
    except Exception as exc:  # noqa: BLE001
        inv.problems.append(f"{label}: архив не читается: {exc}")


def list_seven_zip(path: str) -> list[dict] | None:
    """Записи архива по данным 7-Zip; None — если 7-Zip не смог прочитать."""
    exe = find_seven_zip()
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, "l", "-slt", "-ba", path],
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    records: list[dict] = []
    current: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            if current:
                records.append(current)
                current = {}
            continue
        if " = " in line:
            key, value = line.split(" = ", 1)
            current[key.strip()] = value.strip()
    if current:
        records.append(current)
    return records


def _expand_seven_zip(path: str, label: str, inv: Inventory) -> None:
    records = list_seven_zip(path)
    if records is None:
        inv.problems.append(
            f"{label}: не удалось прочитать содержимое установщика/архива "
            f"(7-Zip недоступен или формат не поддерживается)")
        return
    inv.containers.append(label)
    for record in records:
        name = (record.get("Path") or "").replace("\\", "/")
        attrs = (record.get("Attributes") or "").strip().upper()
        if (not name or record.get("Folder") == "+" or name.endswith("/")
                or attrs.startswith("D")):
            continue
        if record.get("Symbolic Link"):
            inv.problems.append(f"{label}: symlink в архиве: {name}")
        if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
            inv.problems.append(f"{label}: абсолютный путь в архиве: {name}")
        if ".." in name.split("/"):
            inv.problems.append(f"{label}: выход из каталога в архиве: {name}")
        try:
            size = int(record.get("Size") or 0)
        except ValueError:
            size = 0
        try:
            inv.add(Entry(name, size, label))
        except InventoryError:
            return


def _add_pyinstaller_exe(path: str, label: str, inv: Inventory) -> None:
    names = pyinstaller_toc(path)
    if names is None:
        inv.problems.append(
            f"{label}: исполняемый файл вне runtime-каталога не удалось "
            f"проверить как контейнер")
        return
    inv.containers.append(label)
    for name in names:
        norm = name.replace("\\", "/")
        # Onefile распаковывается в `_internal/`: его DLL/PYD — runtime, а не
        # самостоятельные компоненты лицензионного профиля.
        if not norm.startswith("_internal/"):
            norm = "_internal/" + norm
        try:
            inv.add(Entry(norm, 0, label))
        except InventoryError:
            return


def _add_file(path: str, label: str, inv: Inventory, depth: int,
              max_depth: int) -> None:
    """Добавить файл: контейнеры раскрываются, остальные — листовые записи."""
    if label.lower().endswith(".zip") and is_zip(path):
        _expand_zip(_disk_opener(path), label, inv, depth, max_depth)
        return
    if label.lower().endswith(".7z"):
        _expand_seven_zip(path, label, inv)
        return
    if label.lower().endswith(".exe"):
        if is_sfx(path):
            _expand_seven_zip(path, label, inv)
            return
        if pyinstaller_toc(path) is not None:
            _add_pyinstaller_exe(path, label, inv)
            return
    inv.add(Entry(label, os.path.getsize(path), "", _disk_opener(path),
                  _disk_head(path)))


def _walk_dir(root: str, inv: Inventory, max_depth: int) -> None:
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            try:
                _add_file(full, rel, inv, 1, max_depth)
            except InventoryError:
                return


def inspect(target: str, max_depth: int = MAX_DEPTH) -> Inventory:
    """Инвентаризация каталога или одного файла-контейнера."""
    inv = Inventory()
    if os.path.isdir(target):
        _walk_dir(target, inv, max_depth)
    elif os.path.isfile(target):
        label = os.path.basename(target)
        try:
            _add_file(target, label, inv, 1, max_depth)
        except InventoryError:
            pass
    else:
        inv.problems.append(f"путь не найден: {target!r}")
    if not inv.containers and os.path.isfile(target):
        inv.problems.append(
            f"{os.path.basename(target)}: файл не является читаемым "
            f"контейнером (ZIP/SFX/PyInstaller)")
    return inv


def compare_container(container: Inventory,
                      expected: dict[str, int]) -> list[str]:
    """Сверить записи контейнера с инвентарём уже проверенного payload."""
    problems: list[str] = []
    seen: set[str] = set()
    for entry in container.entries:
        path = entry.path
        if path in seen:
            problems.append(f"дубликат в установщике: {path}")
            continue
        seen.add(path)
        if path not in expected:
            problems.append(f"в установщике лишний файл: {path}")
            continue
        if expected[path] != entry.size:
            problems.append(
                f"размер в установщике не совпадает: {path} "
                f"({entry.size} != {expected[path]})")
    for path in expected:
        if path not in seen:
            problems.append(f"в установщике нет файла: {path}")
    return problems
