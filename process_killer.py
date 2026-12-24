"""Process Killer 進入點：不帶參數開啟視窗，帶參數則為命令列模式。"""
import argparse
import os
import sys

import pk_core as core

VERSION = "2.0.0"


def _prepare_stdio():
    # 以 --windowed 打包的 Windows 執行檔沒有主控台，stdout / stderr 為 None
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
        else:
            try:
                stream.reconfigure(errors="replace")
            except (AttributeError, ValueError):
                pass


def _kill_from_cli(names):
    """只要有任何一個進程被終止就回傳 0，否則回傳 1。"""
    any_killed = False
    for name in names:
        result = core.kill_by_name(name)
        if result.killed:
            any_killed = True
            print(f"已終止 {len(result.killed)} 個「{name}」")
        if result.protected:
            print(f"「{name}」是系統關鍵進程，拒絕終止", file=sys.stderr)
        elif result.denied or result.errors:
            print(f"部分「{name}」無法終止，可能需要更高權限", file=sys.stderr)
        elif not result.killed:
            print(f"找不到執行中的「{name}」", file=sys.stderr)
    return 0 if any_killed else 1


def main(argv=None):
    _prepare_stdio()
    parser = argparse.ArgumentParser(prog="process-killer", description="自訂快捷鍵進程終結器")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--kill", nargs="+", metavar="NAME", help="終止指定名稱的進程後結束")
    group.add_argument("--list", action="store_true", help="列出執行中的進程名稱")
    group.add_argument("--version", action="version", version=f"Process Killer {VERSION}")
    args = parser.parse_args(argv)

    core.setup_logging()
    if args.kill:
        return _kill_from_cli(args.kill)
    if args.list:
        print("\n".join(sorted(core.running_names(), key=str.lower)))
        return 0

    try:
        import pk_gui   # 命令列模式不需要 tkinter，延後匯入
    except ImportError as e:
        print(f"無法載入圖形介面：{e}\nLinux 請先安裝 python3-tk", file=sys.stderr)
        return 1
    return pk_gui.run()


if __name__ == "__main__":
    sys.exit(main())
