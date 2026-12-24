import os
import shutil
import subprocess
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def victim(tmp_path):
    """啟動一個名稱獨特的進程供測試終止，回傳 (名稱, 啟動函式)。"""
    if sys.platform == "win32":
        name = "pk_test_victim.exe"
        exe = tmp_path / name
        shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
        cmd = [str(exe), "-n", "60", "127.0.0.1"]
    else:
        name = "pk_test_victim_long_name"    # 超過核心 15 字元上限
        exe = tmp_path / name
        exe.symlink_to(sys.executable)
        cmd = [str(exe), "-c", "import time; time.sleep(60)"]
    procs = []

    def start():
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL)
        procs.append(p)
        time.sleep(0.3)
        assert p.poll() is None
        return p

    yield name, start
    for p in procs:
        if p.poll() is None:
            p.kill()
        p.wait()


def wait_until(condition, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False
