"""Виртуальный аудиокабель (VB-CABLE): скачать, проверить, установить, найти.

Зачем: чтобы «живой перевод» (и реплики) слышали другие, приложение должно
играть в устройство, которое у них стоит микрофоном. В системе такого
устройства нет, а встроенный «Стерео микшер» игры (RedM/Mumble) в списке
микрофонов не показывает.

Схема с кабелем:
    приложение -> «CABLE Input» (воспроизведение)
                -> «CABLE Output» (запись) -> его выбирают микрофоном в игре

Источник и лицензия (проверено 2026-12-01).

Драйвер распространяет VB-Audio (Vincent Burel). Страница продукта —
<https://vb-audio.com/Cable/index.htm>, условия распространения —
<https://vb-audio.com/Services/licensing.htm>. Ключевые пункты:

  * «We allow the distribution of the VB-CABLE package AS IS together with
    your application (freeware or commercial software).»
  * «VB-CABLE may also be embedded in your installer and deployed through a
    silent installation process, provided that our donationware model remains
    applicable.»
  * Атрибуция: в документации/установщике/приложении должно быть указано
    происхождение (www.vb-cable.com) и что это donationware.
  * Профессиональное развёртывание (компании, учреждения, госструктуры), где
    конечный пользователь не может сам поддержать проект, требует покупки
    лицензий у VB-Audio. Это обязанность распространителя, а не приложения.

Поэтому здесь:
  1. единственный источник — официальный файл VB-Audio (никаких GitHub-зеркал
     и никаких `raw.githubusercontent.com/.../HEAD/...`, которые меняются
     без предупреждения);
  2. скачанный пакет обязан совпасть по SHA-256 с проверенным значением;
     если VB-Audio выпустит новую сборку по той же ссылке, пакет принимается
     только при валидной подписи Authenticode от VB-Audio (BUREL VINCENT);
  3. установщик запускается интерактивно от имени администратора (UAC):
     тихая установка драйвера без ведома пользователя не делается.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

APP_NAME = "Auraloom"
UA = {"User-Agent": f"{APP_NAME}/1.0"}

# Официальная ссылка на полный пакет VB-CABLE Driver Pack 45 (октябрь 2024).
# Имя файла версионное: это нормально, VB-Audio публикует пакет именно так.
OFFICIAL_URL = ("https://download.vb-audio.com/Download_CABLE/"
                "VBCABLE_Driver_Pack45.zip")
OFFICIAL_PAGE = "https://vb-audio.com/Cable/index.htm"
LICENSING_PAGE = "https://vb-audio.com/Services/licensing.htm"

# Проверено 2026-12-01: 1 318 877 байт, 34 записи, testzip() = None.
PINNED_SHA256 = (
    "b950e39f01af1d04ea623c8f6d8eb9b6ea5c477c637295fabf20631c85116bfb")
PINNED_SIZE = 1_318_877

# Подпись официального установщика (Get-AuthenticodeSignature, 2026-12-01):
#   Status  = Valid
#   Subject = CN=BUREL VINCENT Entrepreneur individuel, O=BUREL VINCENT
#             Entrepreneur individuel, ..., C=FR, SERIALNUMBER=423 734 177
SIGNER_HINTS = ("burel vincent", "vb-audio", "v.burel")

# Минимальный размер, ниже которого файл точно не является пакетом драйвера.
MIN_PACKAGE_BYTES = 900_000

ATTRIBUTION = ("VB-CABLE — www.vb-cable.com, donationware от VB-Audio "
               "(Vincent Burel): поддержать проект можно на сайте автора.")

ZIP_NAME = "VBCABLE_Driver_Pack45.zip"
SETUP_X64 = "VBCABLE_Setup_x64.exe"
SETUP_X86 = "VBCABLE_Setup.exe"


def _local_app_data() -> str:
    return os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")


def workspace_dir() -> str:
    """Рабочая папка приложения (как в studio_paths)."""
    return os.path.join(_local_app_data(), APP_NAME, "workspace")


def installers_dir() -> str:
    """Папка, куда кладём установщик (в рабочей папке)."""
    path = os.path.join(workspace_dir(), "installers")
    os.makedirs(path, exist_ok=True)
    return path


def search_dirs() -> list[str]:
    """Где искать установщик: рабочая папка, папка рядом с EXE, бандл."""
    dirs = [installers_dir()]
    try:
        import studio_paths as sp
        dirs.append(os.path.join(sp.app_dir(), "installers"))
        dirs.append(os.path.join(sp.resource_dir(), "installers"))
    except Exception:
        pass
    return [d for d in dirs if os.path.isdir(d)]


def zip_path() -> str:
    return os.path.join(installers_dir(), ZIP_NAME)


def setup_path() -> str | None:
    """Путь к установщику (если пакет уже распакован или лежит рядом)."""
    for name in (SETUP_X64, SETUP_X86):
        for base in search_dirs():
            for root, _dirs, files in os.walk(base):
                if name in files:
                    return os.path.join(root, name)
    return None


# ---------------------------------------------------------------------------
# Проверка целостности и происхождения
# ---------------------------------------------------------------------------

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def signature_status(path: str) -> tuple[str, str]:
    """Подпись Authenticode: ('Valid'|'NotSigned'|'Unknown', subject).

    Используем Get-AuthenticodeSignature (встроенная проверка Windows), а не
    самописную проверку PE: она учитывает цепочку сертификатов и отзыв.
    Если PowerShell недоступен, возвращаем 'Unknown' — это не приговор
    пакету, у нас всё равно есть сверка SHA-256.
    """
    if not sys.platform.startswith("win"):
        return "Unknown", ""
    script = ("$s = Get-AuthenticodeSignature -FilePath "
              f"'{path}'; Write-Output $s.Status; "
              "if ($s.SignerCertificate) { Write-Output "
              "$s.SignerCertificate.Subject }")
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, text=True, timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return "Unknown", ""
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    status = lines[0] if lines else "Unknown"
    subject = " ".join(lines[1:]).strip()
    return status, subject


def _signer_is_vb_audio(subject: str) -> bool:
    low = (subject or "").lower()
    return any(hint in low for hint in SIGNER_HINTS)


def verify_package(path: str) -> tuple[bool, str]:
    """Пакет подлинный? (ок, сообщение).

    Принимаем, если совпал SHA-256 проверенного пакета ЛИБО (новая версия по
    той же ссылке) подпись установщика валидна и выдана VB-Audio. Всё
    остальное — отказ: подменённый драйвер хуже, чем отсутствие кабеля.
    """
    if not os.path.isfile(path):
        return False, f"нет файла {path}"
    size = os.path.getsize(path)
    if size < MIN_PACKAGE_BYTES:
        return False, f"файл слишком мал ({size} байт) — это не пакет драйвера"
    digest = sha256_file(path)
    if digest == PINNED_SHA256:
        return True, "SHA-256 совпал с проверенным пакетом VB-CABLE"
    try:
        with zipfile.ZipFile(path) as z:
            broken = z.testzip()
    except Exception as exc:  # noqa: BLE001
        return False, f"архив не читается: {type(exc).__name__}: {exc}"
    if broken:
        return False, f"повреждён файл внутри архива: {broken}"
    exe = ""
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if os.path.basename(name).lower() == SETUP_X64.lower():
                exe = name
                break
        if not exe:
            return False, "в архиве нет VBCABLE_Setup_x64.exe"
        target = os.path.join(tempfile.mkdtemp(prefix="vbcable_"), SETUP_X64)
        try:
            with z.open(exe) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            status, subject = signature_status(target)
        finally:
            try:
                shutil.rmtree(os.path.dirname(target), ignore_errors=True)
            except Exception:
                pass
    if status == "Valid" and _signer_is_vb_audio(subject):
        return True, (f"новая сборка VB-CABLE (SHA-256 {digest[:16]}…), "
                      "подпись VB-Audio валидна")
    return False, ("пакет не совпал с проверенным SHA-256 и не имеет "
                   f"валидной подписи VB-Audio (подпись: {status or '—'}). "
                   f"Скачайте пакет вручную со страницы {OFFICIAL_PAGE} "
                   f"и положите его в {installers_dir()}")


def _extract(zip_file: str) -> None:
    """Распаковать пакет (установщик лежит во вложенной папке)."""
    with zipfile.ZipFile(zip_file) as z:
        z.extractall(installers_dir())


def download(progress=None) -> tuple[bool, str]:
    """Скачать официальный пакет установщика. (ок, сообщение)."""
    dst = zip_path()
    if os.path.exists(dst):
        ok, why = verify_package(dst)
        if ok:
            return True, f"установщик уже скачан: {dst} ({why})"
        try:
            os.remove(dst)
        except OSError:
            pass
    if progress:
        progress("качаю официальный пакет с www.vb-audio.com…")
    tmp = dst + ".part"
    try:
        req = urllib.request.Request(OFFICIAL_URL, headers=UA)
        with urllib.request.urlopen(req, timeout=180) as resp, \
                open(tmp, "wb") as fh:
            shutil.copyfileobj(resp, fh, 1024 * 256)
    except Exception as exc:  # noqa: BLE001
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False, (f"не скачалось с {OFFICIAL_URL}: "
                       f"{type(exc).__name__}: {exc}. Пакет можно положить "
                       f"вручную в {installers_dir()}. {ATTRIBUTION}")
    ok, why = verify_package(tmp)
    if not ok:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False, why
    os.replace(tmp, dst)
    _extract(dst)
    if progress:
        progress(f"скачано и проверено: {os.path.getsize(dst) // 1024} КБ")
    return True, f"установщик скачан и проверен: {dst} ({why})"


# ---------------------------------------------------------------------------
# Состояние драйвера
# ---------------------------------------------------------------------------

def is_installed() -> bool:
    """Есть ли в системе устройства кабеля."""
    return bool(cable_devices())


def driver_files_present() -> bool:
    """Драйвер установлен, но устройств ещё нет (нужна перезагрузка).

    VB-CABLE ставит файлы в C:\\Program Files\\VB\\CABLE и драйвер в
    System32\\drivers; по официальной инструкции после установки нужна
    перезагрузка. Поэтому «устройств нет» не значит «не установлен».
    """
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env)
        if base and os.path.isdir(os.path.join(base, "VB", "CABLE")):
            return True
    windir = os.environ.get("SystemRoot") or "C:\\Windows"
    try:
        for fn in os.listdir(os.path.join(windir, "System32", "drivers")):
            low = fn.lower()
            if low.startswith("vbcable") and low.endswith(".sys"):
                return True
    except Exception:
        pass
    return False


def cable_devices() -> dict:
    """Найти устройства кабеля: {'input': (idx, name), 'output': (idx, name)}."""
    out: dict = {}
    try:
        import sounddevice as sd
        for i, d in enumerate(sd.query_devices()):
            name = d["name"]
            low = name.lower()
            if not any(k in low for k in ("cable", "vb-audio", "vbcable")):
                continue
            if d["max_input_channels"] > 0 and "input" not in out:
                out["input"] = (i, name)
            if d["max_output_channels"] > 0 and "output" not in out:
                out["output"] = (i, name)
    except Exception:
        pass
    return out


def run_installer() -> tuple[bool, str]:
    """Запустить установщик с правами администратора.

    Установка всегда интерактивная: пользователь видит окно VB-CABLE и сам
    нажимает «Install Driver». Так выполняются условия VB-Audio (пользователь
    должен опознать продукт и иметь возможность поддержать проект) и не
    ставится драйвер в обход его согласия.
    """
    setup = setup_path()
    if not setup:
        ok, msg = download()
        if not ok:
            return False, msg
        setup = setup_path()
        if not setup:
            return False, "установщик не найден после скачивания"
    try:
        # ShellExecute с runas -> запрос прав администратора (UAC)
        import ctypes
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", setup, None, os.path.dirname(setup), 1)
        return True, ("открыл установщик: нажми «Install Driver», потом "
                      f"«OK» и перезагрузи компьютер. {ATTRIBUTION}")
    except Exception as exc:  # noqa: BLE001
        # запасной путь: просто запустить (без повышения прав)
        try:
            subprocess.Popen([setup], cwd=os.path.dirname(setup))
            return True, ("запустил установщик. Если попросит права — "
                          "разреши, потом нажми Install Driver. "
                          f"{ATTRIBUTION}")
        except Exception as exc2:  # noqa: BLE001
            return False, f"не запустился: {exc} / {exc2}"


def uninstall_hint() -> str:
    return ("Панель управления VB-CABLE: «Установить VoiceMeeter» или "
            "CABLE Control Panel -> Uninstall Driver")
