import json, os, shutil, subprocess, sys, tempfile, time, tkinter as tk
sys.path.insert(0, os.getcwd())
import pk_gui, pk_hotkeys as hk
pk_gui.core.is_admin = lambda: sys.platform == "win32"    # Linux 一般使用者看到的畫面
WIN = sys.platform == "win32"; tmp = tempfile.mkdtemp(); ext = ".exe" if WIN else ""
src = os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE") if WIN else "/bin/sleep"
procs = []
for n in ("chrome", "Discord"):
    p = os.path.join(tmp, n + ext); shutil.copy(src, p)
    procs.append(subprocess.Popen([p, "-n", "60", "127.0.0.1"] if WIN else [p, "60"], stdout=subprocess.DEVNULL))
names = ["chrome.exe", "Discord.exe", "GTA5_Enhanced.exe", "notepad++.exe"] if WIN else ["chrome", "Discord", "firefox", "steam"]
cfg = os.path.join(tmp, "config.json")
keys = ["ctrl+shift+k", "ctrl+alt+d", "f8", "shift+f9"]
json.dump({"shortcuts": dict(zip(keys, names)), "kill_counts": dict(zip(keys, [12, 3, 5, 0]))}, open(cfg, "w"))
root = tk.Tk(); app = pk_gui.ProcessKillerApp(root, hk.create_backend(), cfg)
root.geometry("760x480+60+60"); root.attributes("-topmost", True); root.lift()
def shoot():
    root.update()
    x, y, w, h = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
    top = y - root.winfo_y(); side = x - root.winfo_x()
    if WIN:
        from PIL import ImageGrab
        ImageGrab.grab((x, y - top, x + w, y + h)).save(sys.argv[1])
    else:
        subprocess.run(["import", "-window", "root", "-crop", f"{w+2}x{h+top+1}+{x-1}+{y-top}", "+repage", sys.argv[1]])
    app.on_closing()
root.after(5000, shoot); root.mainloop()
for p in procs: p.kill()
