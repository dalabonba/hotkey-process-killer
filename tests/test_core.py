import json
import os
import subprocess
import sys

import pk_core as core

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_config_roundtrip(tmp_path):
    path = str(tmp_path / "sub" / "config.json")
    core.save_config(path, {"f8": "測試"}, {"f8": 3})
    assert core.load_config(path) == ({"f8": "測試"}, {"f8": 3})
    assert os.listdir(tmp_path / "sub") == ["config.json"]


def test_missing_config(tmp_path):
    assert core.load_config(str(tmp_path / "none.json")) == ({}, {})


def test_corrupted_config_is_backed_up(tmp_path):
    for content in ('{"shortcuts": {"f8"', "[]", '{"shortcuts": [1]}'):
        path = tmp_path / "config.json"
        path.write_text(content, encoding="utf-8")
        assert core.load_config(str(path)) == ({}, {})
        assert (tmp_path / "config.json.bad").read_text(encoding="utf-8") == content


def test_config_drops_invalid_values(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"shortcuts": {"f8": "a", "f9": 5},
                                "kill_counts": {"f8": "x", "f9": 1}}))
    assert core.load_config(str(path)) == ({"f8": "a"}, {})


def test_kill(victim):
    name, start = victim
    a, b = start(), start()
    assert name in core.running_names()
    result = core.kill_by_name(name.upper())
    assert sorted(result.killed) == sorted([a.pid, b.pid])
    a.wait(5), b.wait(5)
    assert core.kill_by_name(name).killed == []


def test_zombie_is_not_running(victim):
    if sys.platform == "win32":
        return
    name, start = victim
    p = start()
    core.kill_by_name(name)
    os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOWAIT)    # 已結束但刻意不回收
    assert name not in core.running_names()
    assert core.kill_by_name(name).killed == []


def test_wine_process_name():
    class Proc:
        info = {"name": "GTA5_Enhanced.e", "status": "running"}

        def cmdline(self):
            return ["Z:\\games\\GTA5_Enhanced.exe", "-x"]
    if core.IS_LINUX:
        assert core._full_name(Proc()) == "GTA5_Enhanced.exe"


def test_exe_suffix():
    same = core.normalize_name("Chrome.EXE") == core.normalize_name("chrome")
    assert same == core.IS_WINDOWS


def test_protected():
    name = "csrss.exe" if core.IS_WINDOWS else "systemd"
    assert core.is_protected(name.upper())
    result = core.kill_by_name(name)
    assert result.protected and not result.killed


def test_never_kills_itself():
    import psutil
    pid = os.getpid()
    # 只允許比對到自己，確認仍不會被終止
    original = core.iter_processes
    core.iter_processes = lambda: [(psutil.Process(pid), "pk-self")]
    try:
        assert core.kill_by_name("pk-self").killed == []
    finally:
        core.iter_processes = original


def test_debounce():
    now = [0.0]
    d = core.Debouncer(0.7, clock=lambda: now[0])
    assert d.accept("a")
    for _ in range(50):    # 按住不放
        now[0] += 0.05
        assert not d.accept("a")
    assert d.accept("b")
    now[0] += 0.8
    assert d.accept("a")


def test_single_instance(tmp_path):
    path = str(tmp_path / "x.lock")
    first, second = core.SingleInstance(path), core.SingleInstance(path)
    assert first.acquire()
    assert not second.acquire()


def _cli(tmp_path, *args):
    env = dict(os.environ, XDG_STATE_HOME=str(tmp_path), PYTHONIOENCODING="utf-8")
    env.pop("DISPLAY", None)
    return subprocess.run([sys.executable, os.path.join(ROOT, "process_killer.py"), *args],
                          env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)


def test_cli(tmp_path, victim):
    name, start = victim
    start()
    assert name in _cli(tmp_path, "--list").stdout.decode("utf-8", "replace")
    assert _cli(tmp_path, "--kill", name).returncode == 0
    assert _cli(tmp_path, "--kill", "pk-no-such-process").returncode == 1
    assert b"Process Killer" in _cli(tmp_path, "--version").stdout


def test_kernel_threads_are_hidden():
    if core._has_kthreadd():
        assert "kthreadd" not in core.running_names()
