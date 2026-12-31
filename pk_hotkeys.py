"""全域快捷鍵：名稱正規化與各平台後端。

後端共同介面：
    register(hotkey, callback)  註冊失敗時丟出 HotkeyError
    unregister(hotkey)
    refresh()                   由主程式定期呼叫，修復遺失的狀態；
                                可回傳 {hotkey: 原因}，表示註冊後又失效的快捷鍵
    close()
callback 可能在背景執行緒被呼叫，且必須立刻返回。
"""
import glob
import logging
import os
import queue
import re
import select
import struct
import sys
import threading
import time

log = logging.getLogger("process_killer")


class HotkeyError(Exception):
    """快捷鍵格式錯誤或無法註冊，訊息可直接顯示給使用者。"""


# ── 名稱正規化 ────────────────────────────────────────────
MODIFIERS = ("ctrl", "alt", "shift", "win")

_ALIASES = {
    "control": "ctrl", "option": "alt",
    "windows": "win", "super": "win", "meta": "win", "cmd": "win",
    "escape": "esc", "return": "enter", "del": "delete", "ins": "insert",
    "spacebar": "space", "pgup": "page up", "pageup": "page up", "prior": "page up",
    "pgdn": "page down", "pagedown": "page down", "next": "page down",
    "prtsc": "print screen", "printscreen": "print screen", "print": "print screen",
    "break": "pause", "+": "plus",
}


def split_hotkey(hotkey):
    """拆成 (修飾鍵集合, 一般按鍵清單)，不檢查按鍵是否存在。"""
    text = hotkey.strip().lower()
    if text == "+" or re.search(r"\+\s*\+$", text):   # ctrl++ 代表 ctrl 加上「+」鍵
        text = text[:-1] + "plus"
    mods, keys = set(), []
    for part in text.split("+"):
        part = " ".join(part.replace("_", " ").split()) if part.strip() != "_" else "_"
        part = _ALIASES.get(part, part)
        if part in MODIFIERS:
            mods.add(part)
        elif part not in keys:
            keys.append(part)
    return mods, keys


def normalize_hotkey(hotkey):
    """統一寫法，讓 Shift+Ctrl+K 與 ctrl + shift + k 視為同一組。"""
    if re.search(r",\s*[^\s,+]", hotkey):
        # keyboard 套件的多段快捷鍵（例: ctrl+k, ctrl+c），原樣保留
        return hotkey.strip().lower()
    mods, keys = split_hotkey(hotkey)
    if "" in keys:
        raise HotkeyError("「+」前後缺少按鍵名稱")
    if not keys:
        raise HotkeyError("除了 ctrl / alt / shift / win，還需要一個一般按鍵")
    return "+".join([m for m in MODIFIERS if m in mods] + keys)


def is_risky(hotkey):
    """沒有修飾鍵的打字用按鍵（例: k、space），平常打字就會誤觸。"""
    mods, keys = split_hotkey(hotkey)
    if mods - {"shift"}:
        return False
    return any(len(k) == 1 or k in ("space", "enter", "tab", "backspace", "delete",
                                    "plus", "left", "right", "up", "down")
               for k in keys)


# Tk keysym → 本程式的按鍵名稱（錄製快捷鍵用）
_TK_MODIFIERS = {
    "Control_L": "ctrl", "Control_R": "ctrl", "Alt_L": "alt", "Alt_R": "alt",
    "Meta_L": "alt", "Meta_R": "alt", "Shift_L": "shift", "Shift_R": "shift",
    "Super_L": "win", "Super_R": "win", "Win_L": "win", "Win_R": "win",
}
_TK_KEYS = {
    "Escape": "esc", "Return": "enter", "Prior": "page up", "Next": "page down",
    "BackSpace": "backspace", "Print": "print screen", "ISO_Left_Tab": "tab",
    "Tab": "tab", "space": "space", "Delete": "delete", "Insert": "insert",
    "Home": "home", "End": "end", "Pause": "pause",
    "Left": "left", "Right": "right", "Up": "up", "Down": "down",
    "minus": "-", "equal": "=", "bracketleft": "[", "bracketright": "]",
    "backslash": "\\", "semicolon": ";", "apostrophe": "'", "grave": "`",
    "comma": ",", "period": ".", "slash": "/",
    # 按住 shift 時 Tk 回報的是上排符號，還原成實體按鍵（美式配置）
    "exclam": "1", "at": "2", "numbersign": "3", "dollar": "4", "percent": "5",
    "asciicircum": "6", "ampersand": "7", "asterisk": "8", "parenleft": "9",
    "parenright": "0", "underscore": "-", "plus": "=", "braceleft": "[",
    "braceright": "]", "bar": "\\", "colon": ";", "quotedbl": "'",
    "asciitilde": "`", "less": ",", "greater": ".", "question": "/",
}


def tk_modifier(keysym):
    return _TK_MODIFIERS.get(keysym)


def tk_key(keysym):
    """無法辨識時回傳 None。"""
    if keysym in _TK_KEYS:
        return _TK_KEYS[keysym]
    if re.fullmatch(r"[A-Za-z0-9]|F([1-9]|1\d|2[0-4])", keysym):
        return keysym.lower()
    return None


def _single_key(hotkey):
    """拆成 (修飾鍵, 按鍵)；Linux 後端與 Windows 備援只支援「修飾鍵 + 一個按鍵」。"""
    mods, keys = split_hotkey(normalize_hotkey(hotkey))
    if len(keys) != 1:
        raise HotkeyError("只支援修飾鍵加上一個一般按鍵（例: ctrl+shift+k）")
    return mods, keys[0]


# ── Windows：keyboard 套件 ────────────────────────────────
_VK_MODIFIERS = {"ctrl": (0x11,), "alt": (0x12,), "shift": (0x10,), "win": (0x5B, 0x5C)}
_VK_KEYS = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "pause": 0x13, "caps lock": 0x14,
    "esc": 0x1B, "space": 0x20, "page up": 0x21, "page down": 0x22, "end": 0x23,
    "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "print screen": 0x2C, "insert": 0x2D, "delete": 0x2E, "menu": 0x5D,
    "num lock": 0x90, "scroll lock": 0x91,
}
_VK_KEYS.update({f"f{i}": 0x6F + i for i in range(1, 25)})


def _virtual_key(key):
    """按鍵名稱 → Windows 虛擬鍵碼；不支援時回傳 None。"""
    if key in _VK_KEYS:
        return _VK_KEYS[key]
    char = "+" if key == "plus" else key
    if len(char) != 1:
        return None
    import ctypes
    scan = ctypes.windll.user32.VkKeyScanW(ctypes.c_wchar(char))    # 依目前鍵盤配置
    return None if scan & 0xFFFF == 0xFFFF else scan & 0xFF


class KeyPoller:
    """掛鉤的備援：定期查詢按鍵是否按下。

    Windows 認為鍵盤掛鉤回應太慢時會直接移除，且不通知程式，程式開久了快捷鍵便會失效。
    查詢按鍵狀態不需要掛鉤，因此不受影響。與掛鉤重複回報的部分由呼叫端去除。
    """
    _INTERVAL = 0.025    # 一般按鍵動作約 50–100 毫秒

    def __init__(self, is_down):
        self._is_down = is_down
        self._hotkeys = {}    # hotkey -> (修飾鍵, 虛擬鍵碼, callback)
        self._held = set()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="key-poller", daemon=True)

    def start(self):
        self._thread.start()

    def add(self, hotkey, mods, vk, callback):
        self._hotkeys[hotkey] = (frozenset(mods), vk, callback)

    def remove(self, hotkey):
        self._hotkeys.pop(hotkey, None)

    def poll(self):
        hotkeys = list(self._hotkeys.values())
        held = {vk for vk in {vk for _, vk, _ in hotkeys} if self._is_down(vk)}
        pressed = held - self._held    # 只在剛按下的瞬間觸發
        self._held = held
        if pressed:
            mods = {m for m, codes in _VK_MODIFIERS.items() if any(map(self._is_down, codes))}
            for wanted, vk, callback in hotkeys:
                if vk in pressed and wanted == mods:
                    callback()

    def _loop(self):
        while not self._stop.wait(self._INTERVAL):
            try:
                self.poll()
            except Exception:
                log.exception("key poll failed")

    def close(self):
        self._stop.set()
        self._thread.join(1)


class WindowsBackend:
    description = "Windows"
    warning = None

    def __init__(self):
        import keyboard
        self._kb = keyboard
        self._handlers = {}
        self._poller = KeyPoller(self._is_down)
        self._poller.start()

    def register(self, hotkey, callback):
        self.unregister(hotkey)
        try:
            self._handlers[hotkey] = self._kb.add_hotkey(hotkey, callback)
        except Exception as e:
            raise HotkeyError(str(e)) from e
        try:
            mods, key = _single_key(hotkey)
        except HotkeyError:
            return    # 多段或多鍵組合只由掛鉤處理
        vk = _virtual_key(key)
        if vk:
            self._poller.add(hotkey, mods, vk, callback)

    def unregister(self, hotkey):
        self._poller.remove(hotkey)
        handler = self._handlers.pop(hotkey, None)
        if handler is not None:
            try:
                self._kb.remove_hotkey(handler)
            except (KeyError, ValueError) as e:
                log.warning("remove_hotkey(%s) failed: %r", hotkey, e)

    def refresh(self):
        """清除卡住的按鍵。

        Win+L 鎖定、Ctrl+Alt+Del、UAC 視窗出現時，keyboard 收不到按鍵「放開」事件，
        會一直以為 win 之類的鍵還按著，此後所有快捷鍵都比對不到。
        重新註冊無法修正這個狀態，必須與系統實際狀態核對。
        """
        kb = self._kb
        if not kb._pressed_events or self._any_key_down():
            return
        with kb._pressed_events_lock:
            stuck = [e.name for e in kb._pressed_events.values()]
            kb._pressed_events.clear()
        kb._logically_pressed_keys.clear()
        kb._listener.active_modifiers.clear()
        if stuck:
            log.info("cleared stuck keys: %s", stuck)

    @staticmethod
    def _is_down(vk):
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)

    def _any_key_down(self):
        # 0x01–0x06 為滑鼠按鍵，從 0x08 開始才是鍵盤
        return any(self._is_down(vk) for vk in range(0x08, 0xFF))

    def close(self):
        self._poller.close()
        self._kb.unhook_all()
        self._handlers.clear()


# ── Linux / X11：XGrabKey ─────────────────────────────────
_X_KEYSYMS = {
    "esc": "Escape", "enter": "Return", "page up": "Prior", "page down": "Next",
    "backspace": "BackSpace", "print screen": "Print", "tab": "Tab",
    "space": "space", "delete": "Delete", "insert": "Insert", "home": "Home",
    "end": "End", "pause": "Pause", "left": "Left", "right": "Right",
    "up": "Up", "down": "Down", "plus": "plus", "menu": "Menu",
    "caps lock": "Caps_Lock", "scroll lock": "Scroll_Lock", "num lock": "Num_Lock",
}


class X11Backend:
    """向 X server 登記快捷鍵，不需 root，也不會讀取其他按鍵。

    python-xlib 的連線不適合多執行緒共用，所有 X 操作都交給同一條執行緒執行。
    """
    description = "X11"

    def __init__(self, warning=None):
        from Xlib import X, XK, display, error
        self.warning = warning
        self._X, self._XK, self._error = X, XK, error
        try:
            self._display = display.Display()
        except Exception as e:
            raise HotkeyError(f"無法連線到 X server：{e}") from e
        self._root = self._display.screen().root
        self._mod_masks = {"ctrl": X.ControlMask, "shift": X.ShiftMask,
                           "alt": X.Mod1Mask, "win": X.Mod4Mask}
        self._grabs = {}    # hotkey -> (keycode, mask, callback)
        self._lost = {}     # hotkey -> (callback, 原因)；目前配置下無法登記，待下次重試
        self._jobs = queue.Queue()
        self._closed = False
        self._wake_r, self._wake_w = os.pipe()
        self._thread = threading.Thread(target=self._loop, name="x11-hotkeys", daemon=True)
        self._thread.start()

    # 對外介面：把工作丟給 X 執行緒並等待結果
    def _call(self, func, *args):
        if not self._thread.is_alive():
            raise HotkeyError("與 X server 的連線已中斷，請重新啟動程式")
        done, box = threading.Event(), {}
        self._jobs.put((func, args, done, box))
        os.write(self._wake_w, b"x")
        if not done.wait(5):
            raise HotkeyError("X server 沒有回應")
        if "error" in box:
            raise box["error"]

    def register(self, hotkey, callback):
        self._call(self._grab, hotkey, callback)

    def unregister(self, hotkey):
        self._call(self._forget, hotkey)

    def refresh(self):
        return {hotkey: reason for hotkey, (_, reason) in self._lost.copy().items()}

    def close(self):
        if self._closed:
            return
        self._closed = True
        os.write(self._wake_w, b"x")
        self._thread.join(2)

    # 以下只在 X 執行緒執行
    def _lock_variants(self):
        # XGrabKey 要求修飾鍵完全相符，因此 CapsLock / NumLock 開啟的情況也要各登記一次
        X = self._X
        return (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)

    def _keycode(self, key):
        if len(key) == 1:
            keysym = ord(key)   # Latin-1 範圍的 keysym 等於字元碼
        elif re.fullmatch(r"f\d+", key):
            keysym = self._XK.string_to_keysym(key.upper())
        else:
            keysym = self._XK.string_to_keysym(_X_KEYSYMS.get(key, ""))
        code = self._display.keysym_to_keycode(keysym) if keysym else 0
        if not code:
            raise HotkeyError(f"無法辨識按鍵「{key}」")
        return code

    def _grab(self, hotkey, callback):
        X = self._X
        mods, key = _single_key(hotkey)
        code = self._keycode(key)
        mask = 0
        for m in mods:
            mask |= self._mod_masks[m]
        self._ungrab(hotkey)
        for other, (c, m, _) in self._grabs.items():
            if (c, m) == (code, mask):
                raise HotkeyError(f"與「{other}」是同一組按鍵")
        catch = self._error.CatchError(self._error.BadAccess)
        for lock in self._lock_variants():
            self._root.grab_key(code, mask | lock, False,
                                X.GrabModeAsync, X.GrabModeAsync, onerror=catch)
        self._display.sync()
        if catch.get_error():
            self._release(code, mask)
            raise HotkeyError("這組快捷鍵已被桌面環境或其他程式占用")
        self._grabs[hotkey] = (code, mask, callback)

    def _forget(self, hotkey):
        self._lost.pop(hotkey, None)
        self._ungrab(hotkey)

    def _ungrab(self, hotkey):
        entry = self._grabs.pop(hotkey, None)
        if entry:
            self._release(entry[0], entry[1])

    def _release(self, code, mask):
        ignore = self._error.CatchError()
        for lock in self._lock_variants():
            self._root.ungrab_key(code, mask | lock, onerror=ignore)
        self._display.sync()

    def _regrab_all(self):
        """鍵盤配置改變後 keycode 可能不同，全部重新登記。"""
        wanted = {hotkey: callback for hotkey, (_, _, callback) in self._grabs.items()}
        wanted.update({hotkey: callback for hotkey, (callback, _) in self._lost.items()})
        for hotkey in list(self._grabs):
            self._ungrab(hotkey)
        lost = {}
        for hotkey, callback in wanted.items():
            try:
                self._grab(hotkey, callback)
            except HotkeyError as e:
                lost[hotkey] = (callback, str(e))
                log.error("re-grab %s failed: %s", hotkey, e)
        self._lost = lost

    def _handle_events(self):
        X = self._X
        relevant = X.ControlMask | X.ShiftMask | X.Mod1Mask | X.Mod4Mask
        remapped = False
        while self._display.pending_events():
            event = self._display.next_event()
            if event.type == X.KeyPress:
                pressed = (event.detail, event.state & relevant)
                for code, mask, callback in list(self._grabs.values()):
                    if (code, mask) == pressed:
                        callback()
            elif event.type == X.MappingNotify and event.request != X.MappingPointer:
                self._display.refresh_keyboard_mapping(event)
                remapped = True
        if remapped:
            self._regrab_all()

    def _loop(self):
        try:
            while not self._closed:
                self._handle_events()
                # 處理完佇列內的事件才等待，避免事件已被讀進緩衝區卻沒人處理
                select.select([self._display.fileno(), self._wake_r], [], [])
                while not self._jobs.empty():
                    os.read(self._wake_r, 1)
                    func, args, done, box = self._jobs.get()
                    try:
                        func(*args)
                    except Exception as e:
                        box["error"] = e if isinstance(e, HotkeyError) else HotkeyError(str(e))
                    done.set()
            self._display.close()
        except Exception as e:
            log.error("X11 hotkey thread stopped: %r", e)


# ── Linux / Wayland：直接讀取 /dev/input ──────────────────
# Wayland 不允許應用程式登記全域快捷鍵，只能從核心輸入裝置讀取（需 input 群組）。
# 代碼來自 linux/input-event-codes.h，對應的是實體按鍵位置（美式配置）。
_EVDEV_CODES = {
    "esc": 1, "-": 12, "=": 13, "plus": 13, "backspace": 14, "tab": 15,
    "[": 26, "]": 27, "enter": 28, ";": 39, "'": 40, "`": 41, "\\": 43,
    ",": 51, ".": 52, "/": 53, "space": 57, "caps lock": 58,
    "num lock": 69, "scroll lock": 70, "f11": 87, "f12": 88,
    "print screen": 99, "home": 102, "up": 103, "page up": 104, "left": 105,
    "right": 106, "end": 107, "down": 108, "page down": 109, "insert": 110,
    "delete": 111, "pause": 119, "menu": 127,
}
_EVDEV_CODES.update({k: 2 + i for i, k in enumerate("1234567890")})
_EVDEV_CODES.update({k: 16 + i for i, k in enumerate("qwertyuiop")})
_EVDEV_CODES.update({k: 30 + i for i, k in enumerate("asdfghjkl")})
_EVDEV_CODES.update({k: 44 + i for i, k in enumerate("zxcvbnm")})
_EVDEV_CODES.update({f"f{i}": 58 + i for i in range(1, 11)})
_EVDEV_CODES.update({f"f{i}": 170 + i for i in range(13, 25)})
_EVDEV_MODS = {29: "ctrl", 97: "ctrl", 42: "shift", 54: "shift",
               56: "alt", 100: "alt", 125: "win", 126: "win"}


def find_keyboards(path="/proc/bus/input/devices"):
    """回傳所有鍵盤的 /dev/input/eventN。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return []
    found = []
    for block in blocks:
        handlers = re.search(r"^H: Handlers=(.*)$", block, re.M)
        # EV 位元 0x100002 = 同時支援按鍵與自動重複，用來排除電源鍵、滑鼠等裝置
        ev = re.search(r"^B: EV=([0-9a-fA-F]+)$", block, re.M)
        if handlers and ev and int(ev.group(1), 16) & 0x100002 == 0x100002:
            node = re.search(r"\bevent\d+\b", handlers.group(1))
            if node:
                found.append("/dev/input/" + node.group())
    return found


class EvdevBackend:
    description = "Wayland (evdev)"
    warning = None
    _EVENT = struct.Struct("llHHi")   # struct input_event
    _RESCAN_SECONDS = 5

    def __init__(self, find=find_keyboards):
        self._find = find
        self._fds = {}        # path -> fd
        self._pressed = {}    # path -> 該鍵盤目前按下的 keycode
        self._hotkeys = {}    # hotkey -> (mods, keycode, callback)
        self._lock = threading.Lock()
        self._closed = False
        self._scan()
        if not self._fds:
            raise HotkeyError("沒有可讀取的鍵盤裝置")
        self._thread = threading.Thread(target=self._loop, name="evdev-hotkeys", daemon=True)
        self._thread.start()

    def register(self, hotkey, callback):
        mods, key = _single_key(hotkey)
        if key not in _EVDEV_CODES:
            raise HotkeyError(f"無法辨識按鍵「{key}」")
        code = _EVDEV_CODES[key]
        with self._lock:
            for other, (m, c, _) in self._hotkeys.items():
                if other != hotkey and (m, c) == (mods, code):
                    raise HotkeyError(f"與「{other}」是同一組按鍵")
            self._hotkeys[hotkey] = (mods, code, callback)

    def unregister(self, hotkey):
        with self._lock:
            self._hotkeys.pop(hotkey, None)

    def refresh(self):
        pass

    def close(self):
        self._closed = True
        self._thread.join(2)

    def _scan(self):
        """納入新接上的鍵盤。"""
        for path in self._find():
            if path not in self._fds:
                try:
                    self._fds[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    self._pressed[path] = set()
                except OSError as e:
                    log.debug("cannot open %s: %s", path, e)

    def _drop(self, path):
        os.close(self._fds.pop(path))
        self._pressed.pop(path, None)

    def _on_key(self, path, code, value):
        # value：0 放開、1 按下、2 自動重複
        if value == 0:
            self._pressed[path].discard(code)
        elif value == 1:
            self._pressed[path].add(code)
            # 合併所有鍵盤，修飾鍵與按鍵分屬不同裝置時也能觸發
            down = set().union(*self._pressed.values())
            mods = {_EVDEV_MODS[c] for c in down if c in _EVDEV_MODS}
            with self._lock:
                hits = [cb for m, c, cb in self._hotkeys.values() if c == code and m == mods]
            for callback in hits:
                callback()

    def _loop(self):
        next_scan = time.monotonic() + self._RESCAN_SECONDS
        while not self._closed:
            paths = {fd: path for path, fd in self._fds.items()}
            ready, _, _ = select.select(list(paths), [], [], 0.5)
            for fd in ready:
                try:
                    data = os.read(fd, self._EVENT.size * 64)
                except BlockingIOError:
                    continue
                except OSError:
                    data = b""
                if not data:    # 鍵盤已拔除
                    self._drop(paths[fd])
                    continue
                usable = len(data) - len(data) % self._EVENT.size
                for _, _, kind, code, value in self._EVENT.iter_unpack(data[:usable]):
                    if kind == 1:    # EV_KEY
                        self._on_key(paths[fd], code, value)
            if time.monotonic() >= next_scan:
                self._scan()
                next_scan = time.monotonic() + self._RESCAN_SECONDS
        for path in list(self._fds):
            self._drop(path)


# ── 選擇後端 ──────────────────────────────────────────────
class NullBackend:
    """沒有可用後端時的替身：介面仍可開啟並手動終止進程。"""
    description = "無"

    def __init__(self, reason):
        self.warning = reason

    def register(self, hotkey, callback):
        raise HotkeyError(self.warning)

    def unregister(self, hotkey):
        pass

    def refresh(self):
        pass

    def close(self):
        pass


def create_backend():
    try:
        if sys.platform == "win32":
            return WindowsBackend()
        if not sys.platform.startswith("linux"):
            return NullBackend("此作業系統不支援全域快捷鍵")
        if (os.environ.get("XDG_SESSION_TYPE") == "wayland"
                or os.environ.get("WAYLAND_DISPLAY")):
            try:
                return EvdevBackend()
            except HotkeyError as e:
                log.warning("evdev backend unavailable: %s", e)
                return X11Backend(warning="Wayland 限制：請將使用者加入 input 群組，"
                                          "否則快捷鍵只在部分視窗有效")
        return X11Backend()
    except (HotkeyError, ImportError) as e:
        log.error("no hotkey backend: %s", e)
        return NullBackend(f"快捷鍵無法使用：{e}")
