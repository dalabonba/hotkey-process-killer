"""與介面無關的核心邏輯：路徑、日誌、設定檔、進程搜尋與終止。"""
import json
import logging
import os
import re
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

import psutil

IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")

log = logging.getLogger("process_killer")


# ── 路徑 ──────────────────────────────────────────────────
def _base_dir():
    # 打包成執行檔後，__file__ 會指向暫存目錄；改用 sys.executable 取得實際位置
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _xdg_dir(env, *fallback):
    # XDG 規範：非絕對路徑的值必須忽略
    base = os.environ.get(env, "")
    if not os.path.isabs(base):
        base = os.path.join(os.path.expanduser("~"), *fallback)
    return os.path.join(base, "process-killer")


def config_path():
    """Windows 沿用執行檔旁的 config.json；Linux 的程式目錄常不可寫，改用 XDG。"""
    folder = _xdg_dir("XDG_CONFIG_HOME", ".config") if IS_LINUX else _base_dir()
    return os.path.join(folder, "config.json")


def log_path():
    folder = _xdg_dir("XDG_STATE_HOME", ".local", "state") if IS_LINUX else _base_dir()
    return os.path.join(folder, "process_killer.log")


def setup_logging():
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        os.makedirs(os.path.dirname(log_path()), exist_ok=True)
        handler = RotatingFileHandler(log_path(), maxBytes=512 * 1024,
                                      backupCount=1, encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()   # 無法寫日誌不該讓程式無法啟動
    handler.setFormatter(logging.Formatter(
        "[%(asctime)s] [%(levelname)s] [%(threadName)s] %(message)s"))
    log.addHandler(handler)
    logging.raiseExceptions = False


# ── 系統資訊 ──────────────────────────────────────────────
def is_admin():
    if IS_WINDOWS:
        try:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return os.geteuid() == 0


class SingleInstance:
    """以檔案鎖避免重複開啟（兩份程式會重複觸發並互相覆寫設定）。"""

    def __init__(self, path):
        self.path = path
        self._file = None

    def acquire(self):
        """已有另一份程式在執行時回傳 False。"""
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self._file = open(self.path, "a+")
        except OSError as e:
            log.warning("cannot open lock file: %s", e)
            return True   # 目錄不可寫時放行，不阻擋使用
        try:
            if IS_WINDOWS:
                import msvcrt
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._file.close()
            self._file = None
            return False
        return True


# ── 設定檔 ────────────────────────────────────────────────
def load_config(path):
    """回傳 (shortcuts, kill_counts)。檔案損毀時先備份，避免下次存檔把它蓋掉。"""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        shortcuts = data.get("shortcuts") or {}
        counts = data.get("kill_counts") or {}
        shortcuts = {k: v for k, v in shortcuts.items()
                     if isinstance(v, str) and k.strip() and v.strip()}
        counts = {k: v for k, v in counts.items()
                  if k in shortcuts and type(v) is int and v >= 0}
        return shortcuts, counts
    except FileNotFoundError:
        return {}, {}
    except (ValueError, AttributeError) as e:
        backup = path + ".bad"
        log.error("config is corrupted (%s), backed up to %s", e, backup)
        try:
            os.replace(path, backup)
        except OSError as backup_error:
            log.error("config backup failed: %s", backup_error)
        return {}, {}


def save_config(path, shortcuts, kill_counts):
    """先寫暫存檔再取代，寫到一半當機也不會留下半份設定。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"shortcuts": shortcuts, "kill_counts": kill_counts},
                  f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ── 進程 ──────────────────────────────────────────────────
# 終止這些進程會造成藍屏、強制登出或整個系統停擺
_PROTECTED = {
    "win32": {"system", "system idle process", "registry", "secure system",
              "memory compression", "smss", "csrss", "wininit", "winlogon",
              "services", "lsass", "lsaiso", "svchost", "dwm", "fontdrvhost"},
    "linux": {"systemd", "init", "dbus-daemon", "dbus-broker", "systemd-logind",
              "systemd-journald", "systemd-udevd", "xorg", "xwayland",
              "gnome-shell", "gnome-session-binary", "kwin_x11", "kwin_wayland",
              "plasmashell", "gdm", "gdm3", "sddm", "lightdm"},
}
PROTECTED = _PROTECTED["win32" if IS_WINDOWS else "linux"]


def normalize_name(name):
    """比對用的名稱：不分大小寫，Windows 上可省略 .exe。"""
    name = name.strip().lower()
    if IS_WINDOWS and name.endswith(".exe"):
        name = name[:-4]
    return name


def is_protected(name):
    return normalize_name(name) in PROTECTED


def _full_name(proc):
    """取得進程名稱；進程已消失或為殭屍（已終止、待回收）時回傳 None。"""
    name = proc.info.get("name")
    if not name or proc.info.get("status") == psutil.STATUS_ZOMBIE:
        return None
    if IS_LINUX and len(name.encode("utf-8", "replace")) >= 15:
        # 核心只保留 15 個位元組。psutil 會從命令列補回，但認不得 Wine/Proton 的
        # Windows 路徑（例: Z:\games\GTA5_Enhanced.exe），在此自行處理
        try:
            cmdline = proc.cmdline()
        except psutil.Error:
            cmdline = []
        if cmdline:
            base = re.split(r"[\\/]", cmdline[0])[-1]
            if base.startswith(name):
                return base
    return name


def _has_kthreadd():
    """PID 2 是否為核心執行緒的父進程（容器內的 PID 2 可能是一般進程）。"""
    try:
        return IS_LINUX and psutil.Process(2).name() == "kthreadd"
    except psutil.Error:
        return False


def iter_processes():
    """逐一產生 (process, name)。"""
    # Windows 查詢 status 需逐一列舉執行緒，成本高且沒有殭屍進程，故只在其他平台取用
    attrs = ["name"] if IS_WINDOWS else ["name", "status", "ppid"]
    skip_kernel = _has_kthreadd()
    for proc in psutil.process_iter(attrs):
        if skip_kernel and (proc.pid == 2 or proc.info["ppid"] == 2):
            continue    # 核心執行緒無法終止，列出來只會干擾
        name = _full_name(proc)
        if name:
            yield proc, name


def running_names():
    """目前執行中的進程名稱（保留原始大小寫）。"""
    return {name for _, name in iter_processes()}


def _own_pids():
    """本程式自身。PyInstaller onefile 另有一個同名的啟動器父進程，也要排除。"""
    pids = {os.getpid()}
    if getattr(sys, "frozen", False):
        pids.add(os.getppid())
    return pids


class KillResult:
    def __init__(self):
        self.killed = []    # 已終止的 PID
        self.denied = []    # 權限不足的 PID
        self.errors = []    # 其他錯誤訊息
        self.protected = False


def kill_by_name(process_name):
    """終止所有同名進程。"""
    result = KillResult()
    target = normalize_name(process_name)
    if target in PROTECTED:
        log.warning("refused to kill protected process %s", process_name)
        result.protected = True
        return result
    own = _own_pids()
    for proc, name in iter_processes():
        if normalize_name(name) != target or proc.pid in own:
            continue
        try:
            proc.kill()
            result.killed.append(proc.pid)
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            result.denied.append(proc.pid)
        except Exception as e:
            result.errors.append(f"PID {proc.pid}: {e}")
    log.info("kill %s: killed=%s denied=%s errors=%s",
             process_name, result.killed, result.denied, result.errors)
    return result


class Debouncer:
    """按住按鍵時系統會不斷重送事件；同一快捷鍵要停頓 interval 秒後才算新的一次。"""

    def __init__(self, interval=0.7, clock=time.monotonic):
        self.interval = interval
        self._clock = clock
        self._last = {}
        self._lock = threading.Lock()    # 掛鉤與備援輪詢可能同時回報同一次按鍵

    def accept(self, key):
        with self._lock:
            now = self._clock()
            last = self._last.get(key)
            self._last[key] = now
        return last is None or now - last >= self.interval
