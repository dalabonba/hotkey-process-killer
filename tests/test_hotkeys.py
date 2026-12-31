import os
import struct
import sys
import time

import pytest
from conftest import wait_until

import pk_hotkeys as hk

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.mark.parametrize("raw, expected", [
    ("Shift + Ctrl+K", "ctrl+shift+k"),
    ("F8", "f8"),
    ("control+windows+PgUp", "ctrl+win+page up"),
    ("ctrl++", "ctrl+plus"),
    ("+", "plus"),
    ("ctrl+,", "ctrl+,"),
    ("ctrl+_", "ctrl+_"),
    ("page_up", "page up"),
    ("Ctrl+K, Ctrl+C", "ctrl+k, ctrl+c"),
])
def test_normalize(raw, expected):
    assert hk.normalize_hotkey(raw) == expected
    assert hk.normalize_hotkey(expected) == expected


@pytest.mark.parametrize("raw", ["", "ctrl", "ctrl+shift", "ctrl+", "+k", "ctrl+ +k"])
def test_normalize_rejects(raw):
    with pytest.raises(hk.HotkeyError):
        hk.normalize_hotkey(raw)


def test_risky():
    assert hk.is_risky("k") and hk.is_risky("shift+k") and hk.is_risky("space")
    assert not hk.is_risky("f8") and not hk.is_risky("ctrl+k")


def test_tk_keysyms():
    assert hk.tk_key("K") == "k"
    assert hk.tk_key("exclam") == "1"
    assert hk.tk_key("F12") == "f12"
    assert hk.tk_key("XF86AudioMute") is None
    assert hk.tk_modifier("Control_R") == "ctrl"


# ── X11 ───────────────────────────────────────────────────
@pytest.fixture
def x11():
    if not os.environ.get("DISPLAY"):
        pytest.skip("no display")
    backend = hk.X11Backend()
    yield backend
    backend.close()


def x_press(*names):
    from Xlib import X, XK, display
    from Xlib.ext import xtest
    d = display.Display()
    codes = [d.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
    for c in codes:
        xtest.fake_input(d, X.KeyPress, c)
    for c in reversed(codes):
        xtest.fake_input(d, X.KeyRelease, c)
    d.sync()
    d.close()


@linux
def test_x11_trigger_and_unregister(x11):
    hits = []
    x11.register("ctrl+shift+k", lambda: hits.append(1))
    x_press("Control_L", "k")    # 修飾鍵不符，不應觸發
    x_press("Control_L", "Shift_L", "k")
    assert wait_until(lambda: hits)
    assert hits == [1]
    x11.unregister("ctrl+shift+k")
    x_press("Control_L", "Shift_L", "k")
    assert not wait_until(lambda: len(hits) > 1, 0.3)


@linux
def test_x11_works_with_num_and_caps_lock(x11):
    hits = []
    x11.register("f8", lambda: hits.append(1))
    for lock in ("Caps_Lock", "Num_Lock"):
        x_press(lock)
        try:
            before = len(hits)
            x_press("F8")
            assert wait_until(lambda: len(hits) == before + 1), lock
        finally:
            x_press(lock)


@linux
def test_x11_conflict_and_bad_key(x11):
    other = hk.X11Backend()
    try:
        other.register("ctrl+f9", lambda: None)
        with pytest.raises(hk.HotkeyError, match="占用"):
            x11.register("ctrl+f9", lambda: None)
        other.unregister("ctrl+f9")
        x11.register("ctrl+f9", lambda: None)
        with pytest.raises(hk.HotkeyError, match="無法辨識"):
            x11.register("ctrl+nosuchkey", lambda: None)
        with pytest.raises(hk.HotkeyError):
            x11.register("a+b", lambda: None)
    finally:
        other.close()


@linux
def test_x11_keymap_covers_all_names(x11):
    for key in [*hk._X_KEYSYMS, *"abz09-=[];'`\\,./", "f1", "f12"]:
        x11._keycode(key)


@linux
def test_x11_survives_layout_change(x11):
    hits = []
    x11.register("ctrl+k", lambda: hits.append(1))
    original = x11._keycode

    def missing(key):
        raise hk.HotkeyError("無法辨識")
    x11._keycode = missing
    x11._call(x11._regrab_all)
    assert list(x11.refresh()) == ["ctrl+k"]
    x11._keycode = original
    x11._call(x11._regrab_all)    # 切回原配置後自動恢復
    assert x11.refresh() == {}
    x_press("Control_L", "k")
    assert wait_until(lambda: hits)


# ── evdev（以 FIFO 模擬鍵盤裝置）──────────────────────────
@linux
def test_evdev(tmp_path):
    paths = [str(tmp_path / n) for n in ("event0", "event1")]
    for p in paths:
        os.mkfifo(p)
    backend = hk.EvdevBackend(find=lambda: paths)
    kbd, kbd2 = (os.open(p, os.O_WRONLY) for p in paths)

    def send(fd, code, value):
        os.write(fd, struct.pack("llHHi", 0, 0, 1, code, value))
    hits = []
    try:
        backend.register("ctrl+shift+k", lambda: hits.append(1))
        send(kbd, 29, 1), send(kbd, 37, 1), send(kbd, 37, 0)    # 只有 ctrl+k
        assert not wait_until(lambda: hits, 0.2)
        send(kbd2, 54, 1)    # 另一把鍵盤的右 shift
        assert wait_until(lambda: backend._pressed[paths[1]] == {54})
        send(kbd, 37, 1), send(kbd, 37, 2), send(kbd, 37, 2)
        assert wait_until(lambda: hits)
        assert hits == [1]
        os.close(kbd2)    # 拔除鍵盤後，剩下的仍可運作
        kbd2 = None
        assert wait_until(lambda: paths[1] not in backend._fds)
        with pytest.raises(hk.HotkeyError):
            backend.register("ctrl+nosuchkey", lambda: None)
        backend.register("ctrl+=", lambda: None)
        with pytest.raises(hk.HotkeyError, match="同一組"):
            backend.register("ctrl+plus", lambda: None)
    finally:
        os.close(kbd)
        if kbd2:
            os.close(kbd2)
        backend.close()


@linux
def test_find_keyboards(tmp_path):
    f = tmp_path / "devices"
    f.write_text('N: Name="Power Button"\nH: Handlers=kbd event0 \nB: EV=3\n\n'
                 'N: Name="AT Keyboard"\nH: Handlers=sysrq kbd event3 leds \nB: EV=120013\n\n'
                 'N: Name="Mouse"\nH: Handlers=mouse0 event4 \nB: EV=17\n')
    assert hk.find_keyboards(str(f)) == ["/dev/input/event3"]
    assert hk.find_keyboards(str(tmp_path / "none")) == []


# ── Windows ───────────────────────────────────────────────
def win_press(*scan_codes, release=True):
    """直接呼叫 keyboard 的掛鉤回呼：CI 的 Windows 工作階段收不到 SendInput 模擬的按鍵。"""
    import keyboard

    def feed(kind, code):
        keyboard._listener.direct_callback(keyboard.KeyboardEvent(kind, code, name=str(code)))
        time.sleep(0.05)
    for code in scan_codes:
        feed(keyboard.KEY_DOWN, code)
    for code in reversed(scan_codes if release else ()):
        feed(keyboard.KEY_UP, code)


@windows
def test_windows_trigger_and_stuck_key_recovery():
    CTRL, SHIFT, F9, WIN = 29, 42, 67, 91
    backend = hk.WindowsBackend()
    hits = []
    try:
        backend.register("ctrl+shift+f9", lambda: hits.append(1))
        win_press(CTRL, SHIFT, F9)
        assert wait_until(lambda: len(hits) == 1)

        win_press(WIN, release=False)    # Win+L：收到按下，卻收不到放開
        win_press(CTRL, SHIFT, F9)
        assert not wait_until(lambda: len(hits) > 1, 0.5)    # 舊版從此失效

        backend.refresh()
        win_press(CTRL, SHIFT, F9)
        assert wait_until(lambda: len(hits) == 2)

        backend.unregister("ctrl+shift+f9")
        win_press(CTRL, SHIFT, F9)
        assert not wait_until(lambda: len(hits) > 2, 0.5)
        with pytest.raises(hk.HotkeyError):
            backend.register("ctrl+nosuchkey", lambda: None)
    finally:
        backend.close()


# ── Windows 掛鉤備援 ──────────────────────────────────────
def test_poller_edges_and_modifiers():
    CTRL, SHIFT, K = 0x11, 0x10, 0x4B
    down, hits = set(), []
    poller = hk.KeyPoller(down.__contains__)
    poller.add("ctrl+k", {"ctrl"}, K, lambda: hits.append(1))
    for keys, expected in (({K}, 0), (set(), 0), ({CTRL}, 0), ({CTRL, K}, 1),
                           ({CTRL, K}, 1), ({CTRL}, 1), ({CTRL, SHIFT, K}, 1),
                           (set(), 1), ({CTRL, K}, 2)):
        down.clear()
        down.update(keys)
        poller.poll()
        assert len(hits) == expected, keys
    poller.remove("ctrl+k")
    down.clear(), poller.poll()
    down.update({CTRL, K}), poller.poll()
    assert len(hits) == 2


@windows
def test_windows_virtual_keys():
    names = {"k": 0x4B, "5": 0x35, "f9": 0x78, "f24": 0x87, "home": 0x24, "-": 0xBD, "plus": 0xBB}
    assert {n: hk._virtual_key(n) for n in names} == names
    assert hk._virtual_key("nosuchkey") is None


@windows
def test_windows_works_after_hook_is_silently_removed(monkeypatch):
    """不餵入任何掛鉤事件，等同掛鉤已被系統移除。"""
    down, hits = set(), []
    monkeypatch.setattr(hk.WindowsBackend, "_is_down", staticmethod(down.__contains__))
    backend = hk.WindowsBackend()
    try:
        backend.register("ctrl+shift+f9", lambda: hits.append(1))
        backend.register("ctrl+k, ctrl+c", lambda: None)    # 多段快捷鍵仍可註冊
        down.update({0x11, 0x10, 0x78})
        assert wait_until(lambda: hits)
        time.sleep(0.2)
        assert hits == [1]
    finally:
        backend.close()
