import json
import tkinter as tk

import pytest
from conftest import wait_until

import pk_gui
import pk_hotkeys as hk


class FakeBackend:
    warning = None

    def __init__(self):
        self.callbacks = {}

    def register(self, hotkey, callback):
        if hotkey == "ctrl+f1":
            raise hk.HotkeyError("占用")
        self.callbacks[hotkey] = callback

    def unregister(self, hotkey):
        self.callbacks.pop(hotkey, None)

    def refresh(self):
        pass

    def close(self):
        self.callbacks.clear()


@pytest.fixture(scope="module")
def tk_root():
    # 共用一個 Tk：Windows 上反覆建立 Tk 直譯器，偶爾會讀不到 init.tcl
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def make_app(tk_root, tmp_path, monkeypatch):
    dialogs = []
    for kind in ("showwarning", "showerror", "showinfo"):
        monkeypatch.setattr(pk_gui.messagebox, kind, lambda *a, k=kind: dialogs.append(k))
    monkeypatch.setattr(pk_gui.messagebox, "askyesno", lambda *a: False)
    config = tmp_path / "config.json"
    apps = []

    def make(data=None):
        if data:
            config.write_text(json.dumps(data), encoding="utf-8")
        app = pk_gui.ProcessKillerApp(tk.Toplevel(tk_root), FakeBackend(), str(config))
        app.dialogs = dialogs
        app.saved = lambda: json.loads(config.read_text(encoding="utf-8"))
        app.pump = lambda cond, t=6: wait_until(lambda: (app.root.update(), cond())[1], t)
        apps.append(app)
        return app

    yield make
    while apps:
        apps.pop().on_closing()


def add(app, proc, hotkey):
    app.proc_field.set(proc)
    app.hotkey_field.set(hotkey)
    app._add_shortcut()


def test_add_duplicate_delete(make_app):
    app = make_app()
    add(app, "foo", "Shift+Ctrl+K")
    assert app.saved()["shortcuts"] == {"ctrl+shift+k": "foo"}
    assert app.proc_field.get() == app.hotkey_field.get() == ""
    add(app, "bar", "ctrl+shift+k")
    assert app.dialogs == ["showwarning"]
    app.tree.selection_set("ctrl+shift+k")
    app._delete_shortcut()
    assert app.saved() == {"shortcuts": {}, "kill_counts": {}}
    assert not app.backend.callbacks and not app.tree.get_children()


def test_rejects_bad_input(make_app):
    app = make_app()
    protected = "csrss.exe" if pk_gui.core.IS_WINDOWS else "systemd"
    for proc, hotkey in (("", "f8"), ("foo", ""), (protected, "f8"),
                         ("foo", "ctrl"), ("foo", "ctrl+f1"), ("foo", "k")):
        add(app, proc, hotkey)
    assert app.shortcuts == {}
    assert len(app.dialogs) == 5    # 最後一項是 askyesno 選否


def test_hotkey_kills_once_and_persists_count(make_app, victim):
    name, start = victim
    p = start()
    app = make_app({"shortcuts": {"shift+ctrl+k": name}, "kill_counts": {"shift+ctrl+k": 2}})
    hotkey = "ctrl+shift+k"
    state = lambda: app.tree.item(hotkey, "values")[2]
    assert app.pump(lambda: "執行中" in state())
    for _ in range(5):
        app.backend.callbacks[hotkey]()
    assert app.pump(lambda: app.kill_counts[hotkey] == 3)
    p.wait(5)
    assert app.saved()["kill_counts"] == {hotkey: 3}
    assert app.pump(lambda: "未執行" in state())


def test_numeric_hotkey_and_selection_kept(make_app, victim):
    """舊版會把「5」轉成整數，導致刪除與手動終止失效。"""
    name, start = victim
    start()
    app = make_app({"shortcuts": {"5": name, "page up": "bar"}})
    app.tree.selection_set("5", "page up")
    app._refresh_tree()
    assert app.tree.selection() == ("5", "page up")
    app._manual_kill()
    assert app.pump(lambda: app.kill_counts["5"] == 1)
    app._delete_shortcut()
    assert app.shortcuts == {}


def test_failed_registration_is_visible(make_app):
    app = make_app({"shortcuts": {"ctrl+f1": "foo", "f8": "bar"}})
    assert app.tree.item("ctrl+f1", "values")[2] == "快捷鍵無效"
    assert "1 個快捷鍵註冊失敗" in app.status_label.cget("text")


def test_recording(make_app):
    app = make_app({"shortcuts": {"f8": "foo"}})
    app._toggle_recording()
    app.backend.callbacks["f8"]()    # 錄製中不得觸發既有快捷鍵

    class E:
        def __init__(self, keysym):
            self.keysym = keysym
    for k in ("Shift_L", "Control_L", "exclam"):
        assert app._on_record_press(E(k)) == "break"
    assert app.hotkey_field.get() == "ctrl+shift+1"
    assert not app._recording
    assert not app._debounce._last


def test_picking_from_dropdown_is_kept(make_app):
    """下拉清單會先搶走焦點、換掉內容，欄位才重新取得焦點。"""
    field = make_app().proc_field
    assert field.get() == ""
    field.widget.set("picked")
    assert field.get() == "picked"
    field._hide()    # FocusIn
    assert field.get() == "picked"


def test_colliding_config_entries_are_kept(make_app):
    app = make_app({"shortcuts": {"shift+ctrl+k": "a", "ctrl+shift+k": "b"}})
    assert app.shortcuts == {"shift+ctrl+k": "a", "ctrl+shift+k": "b"}
