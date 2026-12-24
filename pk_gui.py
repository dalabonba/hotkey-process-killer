"""tkinter 圖形介面。

執行緒規則：只有主執行緒能操作 tkinter 與修改 shortcuts / kill_counts；
背景執行緒一律透過 ui_queue 把結果交回主執行緒，且不得持有 app 或任何 tkinter 物件：
Tk 若在其他執行緒被垃圾回收，Tcl 會直接讓整個程式中止。
"""
import gc
import logging
import os
import queue
import sys
import threading
import tkinter as tk
import unicodedata
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import pk_core as core
import pk_hotkeys as hk

log = logging.getLogger("process_killer")

# ── 顏色主題 ──────────────────────────────────────────────
BG        = "#0f0f13"
BG2       = "#1a1a24"
BG3       = "#22222f"
ACCENT    = "#ff4d6d"
ACCENT2   = "#ff8fa3"
GREEN     = "#39d353"
YELLOW    = "#ffd166"
RED       = "#c0392b"
TEXT      = "#e8e8f0"
TEXT_DIM  = "#7070a0"
BORDER    = "#2e2e45"

PROC_HINT = "例: chrome.exe" if core.IS_WINDOWS else "例: firefox"
HOTKEY_HINT = "例: ctrl+shift+k"

SCAN_SECONDS = 3
READY_TEXT = "就緒 — 所有快捷鍵監聽中"


def _ui(text):
    """Linux 上移除圖示：部分 Tk / libXft 版本繪製彩色 emoji 會直接讓程式崩潰。"""
    if core.IS_WINDOWS:
        return text
    kept = "".join(c for c in text
                   if c in "●○" or unicodedata.category(c) not in ("So", "Cs"))
    return kept.replace("\ufe0f", "").strip()


class HintField:
    """替 Entry / Combobox 加上灰色提示文字，並確保提示不會被當成輸入值。"""

    def __init__(self, widget, hint, set_dim):
        self.widget, self.hint, self._set_dim = widget, hint, set_dim
        self._showing = False
        widget.bind("<FocusIn>", lambda e: self._hide(), add="+")
        widget.bind("<FocusOut>", lambda e: self._show_if_empty(), add="+")
        self._show_if_empty()

    def get(self):
        text = self.widget.get()
        return "" if self._showing and text == self.hint else text.strip()

    def set(self, text):
        self._hide()
        self.widget.delete(0, tk.END)
        self.widget.insert(0, text)
        if self.widget.focus_get() is not self.widget:
            self._show_if_empty()

    def _hide(self):
        if self._showing:
            self._showing = False
            # 從下拉選單挑選時，內容會先被換掉才收到 FocusIn，此時不能清空
            if self.widget.get() == self.hint:
                self.widget.delete(0, tk.END)
            self._set_dim(False)

    def _show_if_empty(self):
        if not self._showing and not self.widget.get().strip():
            self.widget.delete(0, tk.END)
            self.widget.insert(0, self.hint)
            self._showing = True
            self._set_dim(True)


def _scan_worker(ui_queue, rescan, closing):
    """掃描進程較慢，放在背景執行，介面才不會卡頓。"""
    while not closing.is_set():
        rescan.clear()
        try:
            ui_queue.put(("scanned", core.running_names()))
        except Exception:
            log.exception("process scan failed")
        rescan.wait(SCAN_SECONDS)


def _kill_worker(ui_queue, hotkey, proc):
    ui_queue.put(("killed", hotkey, proc, core.kill_by_name(proc)))


class ProcessKillerApp:
    def __init__(self, root, backend, config_file):
        self.root = root
        self.backend = backend
        self.config_file = config_file

        self.shortcuts = {}      # hotkey -> 進程名稱
        self.kill_counts = {}    # hotkey -> 次數
        self.failed = {}         # hotkey -> 註冊失敗原因
        self.lost = {}           # hotkey -> 註冊後又失效的原因（例: 切換鍵盤配置）
        self.running = set()     # 執行中的進程名稱（原始大小寫）

        self._ui_queue = queue.Queue()
        self._rescan = threading.Event()
        self._closing = threading.Event()
        self._debounce = core.Debouncer()
        self._status_timer = None
        self._recording = False
        self._record_mods = set()

        self.root.title(_ui("⚡ Process Killer — 快捷鍵進程終結器"))
        self.root.geometry("760x560")
        self.root.minsize(720, 480)
        self.root.configure(bg=BG)

        self._load()
        self._build_ui()
        self._register_all_hotkeys()
        self._refresh_tree()

        self._scanner = threading.Thread(
            target=_scan_worker, args=(self._ui_queue, self._rescan, self._closing),
            name="scanner", daemon=True)
        self._scanner.start()
        self._poll_ui_queue()
        self._refresh_backend()

    # ── 設定 ───────────────────────────────────────────────
    def _load(self):
        shortcuts, counts = core.load_config(self.config_file)
        for raw, proc in shortcuts.items():
            try:
                hotkey = hk.normalize_hotkey(raw)
            except hk.HotkeyError:
                hotkey = raw
            if hotkey != raw and (hotkey in shortcuts or hotkey in self.shortcuts):
                hotkey = raw    # 正規化後撞名時保留原寫法，不遺失使用者的設定
            self.shortcuts[hotkey] = proc
            self.kill_counts[hotkey] = counts.get(raw, 0)
        log.info("loaded %d shortcuts from %s", len(self.shortcuts), self.config_file)

    def _save(self):
        try:
            core.save_config(self.config_file, self.shortcuts, self.kill_counts)
            return True
        except OSError as e:
            log.error("save config failed: %s", e)
            self._set_status(f"⚠ 設定無法儲存：{e.strerror or e}", YELLOW)
            return False

    # ── UI 建構 ────────────────────────────────────────────
    def _init_fonts(self):
        available = set(tkfont.families(self.root))
        family = next((f for f in ("Consolas", "DejaVu Sans Mono", "Noto Sans Mono",
                                   "Liberation Mono") if f in available), "monospace")
        self.f_main  = (family, 10)
        self.f_bold  = (family, 10, "bold")
        self.f_title = (family, 18, "bold")
        self.f_sub   = (family, 9)

    def _init_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Kill.Treeview", background=BG2, foreground=TEXT,
                        fieldbackground=BG2, font=self.f_main, rowheight=28, borderwidth=0)
        style.configure("Kill.Treeview.Heading", background=BG3, foreground=TEXT_DIM,
                        font=self.f_bold, relief="flat")
        style.map("Kill.Treeview.Heading", background=[("active", BORDER)])
        style.map("Kill.Treeview", background=[("selected", ACCENT)],
                  foreground=[("selected", "white")])
        for name, color in (("Kill.TCombobox", TEXT), ("Hint.TCombobox", TEXT_DIM)):
            style.configure(name, fieldbackground=BG3, background=BG3, foreground=color,
                            arrowcolor=TEXT_DIM, insertcolor=ACCENT, bordercolor=BORDER,
                            lightcolor=BG3, darkcolor=BG3, padding=5)
            style.map(name, bordercolor=[("focus", ACCENT)])
        for option, value in (("background", BG3), ("foreground", TEXT),
                              ("selectBackground", ACCENT), ("selectForeground", "white"),
                              ("font", self.f_main)):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)

    def _button(self, parent, text, command, color, **kw):
        return tk.Button(parent, text=_ui(text), font=self.f_bold, bg=color, fg="white",
                         relief=tk.FLAT, activebackground=kw.pop("active", color),
                         activeforeground="white", cursor="hand2", bd=0,
                         highlightthickness=0, padx=14, pady=6, command=command, **kw)

    def _separator(self):
        tk.Frame(self.root, bg=BORDER, height=1).pack(fill=tk.X)

    def _build_ui(self):
        self._init_fonts()
        self._init_styles()

        # 頂部標題列
        header = tk.Frame(self.root, bg=BG, pady=12)
        header.pack(fill=tk.X, padx=20)
        tk.Label(header, text=_ui("⚡ PROCESS KILLER"), font=self.f_title,
                 fg=ACCENT, bg=BG).pack(side=tk.LEFT)
        admin = core.is_admin()
        admin_name = "管理員模式" if core.IS_WINDOWS else "root 模式"
        tk.Label(header, font=self.f_sub, bg=BG, fg=GREEN if admin else YELLOW,
                 text=_ui(f"🔑 {admin_name}" if admin
                          else "⚠ 一般模式（部分進程可能無法終止）")
                 ).pack(side=tk.RIGHT, pady=4)
        self._separator()

        if self.backend.warning:
            tk.Label(self.root, text=_ui(f"⚠ {self.backend.warning}"), font=self.f_sub,
                     fg=BG, bg=YELLOW, pady=4, wraplength=700).pack(fill=tk.X)

        # 新增區塊
        add_frame = tk.Frame(self.root, bg=BG2, pady=12)
        add_frame.pack(fill=tk.X)
        inner = tk.Frame(add_frame, bg=BG2)
        inner.pack(padx=20)
        for col, text in ((0, "進程名稱"), (2, "快捷鍵")):
            tk.Label(inner, text=text, font=self.f_sub, fg=TEXT_DIM, bg=BG2).grid(
                row=0, column=col, sticky="w")

        proc_box = ttk.Combobox(inner, width=24, font=self.f_main, style="Kill.TCombobox")
        proc_box.configure(postcommand=self._fill_process_list)
        proc_box.grid(row=1, column=0, sticky="ns")
        self.proc_field = HintField(
            proc_box, PROC_HINT,
            lambda dim: proc_box.configure(style="Hint.TCombobox" if dim else "Kill.TCombobox"))

        tk.Label(inner, text="→", font=self.f_bold, fg=ACCENT, bg=BG2).grid(
            row=1, column=1, padx=8)

        hk_entry = tk.Entry(inner, width=20, font=self.f_main, bg=BG3, fg=TEXT,
                            insertbackground=ACCENT, relief=tk.FLAT, highlightthickness=1,
                            highlightcolor=ACCENT, highlightbackground=BORDER)
        hk_entry.grid(row=1, column=2, ipady=6)
        self.hotkey_field = HintField(
            hk_entry, HOTKEY_HINT,
            lambda dim: hk_entry.configure(fg=TEXT_DIM if dim else TEXT))
        hk_entry.bind("<KeyPress>", self._on_record_press)
        hk_entry.bind("<KeyRelease>", self._on_record_release)
        hk_entry.bind("<FocusOut>", lambda e: self._stop_recording(), add="+")
        for widget in (proc_box, hk_entry):
            widget.bind("<Return>", lambda e: None if self._recording else self._add_shortcut(),
                        add="+")

        self.record_btn = self._button(inner, "⏺ 錄製", self._toggle_recording, BORDER,
                                       active=TEXT_DIM)
        self.record_btn.grid(row=1, column=3, padx=(6, 0))
        self._button(inner, "＋ 新增", self._add_shortcut, ACCENT, active=ACCENT2).grid(
            row=1, column=4, padx=(6, 0))

        tk.Label(inner, text="按「錄製」後直接按下組合鍵，或手動輸入，例: ctrl+shift+k / alt+f9",
                 font=self.f_sub, fg=TEXT_DIM, bg=BG2).grid(
            row=2, column=0, columnspan=5, sticky="w", pady=(6, 0))
        self._separator()

        # 底部按鈕列（先 pack，視窗縮小時才不會被列表擠掉）
        btn_bar = tk.Frame(self.root, bg=BG, pady=10)
        btn_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=20)
        tk.Frame(self.root, bg=BORDER, height=1).pack(side=tk.BOTTOM, fill=tk.X)
        self._button(btn_bar, "🗑  刪除選取", self._delete_shortcut, RED).pack(
            side=tk.LEFT, padx=(0, 8))
        self._button(btn_bar, "⚡ 立刻手動終止", self._manual_kill, ACCENT,
                     active=ACCENT2).pack(side=tk.LEFT)
        self.status_label = tk.Label(btn_bar, font=self.f_sub, bg=BG, anchor="e")
        self.status_label.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(12, 0))
        self._show_ready()

        # 主列表
        list_frame = tk.Frame(self.root, bg=BG)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=8)
        self.tree = ttk.Treeview(list_frame, columns=("process", "hotkey", "running", "kills"),
                                 show="headings", style="Kill.Treeview")
        for col, text, width, anchor in (("process", "⬛  進程名稱", 210, "w"),
                                         ("hotkey", "⌨  快捷鍵", 190, "w"),
                                         ("running", "狀態", 130, "center"),
                                         ("kills", "已終止次數", 100, "center")):
            self.tree.heading(col, text=_ui(text))
            self.tree.column(col, width=width, anchor=anchor)
        self.tree.tag_configure("failed", foreground=YELLOW)
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<Delete>", lambda e: self._delete_shortcut())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._explain_failure())

    def _fill_process_list(self):
        names = sorted(self.running, key=str.lower)
        typed = self.proc_field.get().lower()
        matches = [n for n in names if typed in n.lower()]
        exact = any(n.lower() == typed for n in names)
        self.proc_field.widget["values"] = names if exact or not matches else matches

    # ── 錄製快捷鍵 ─────────────────────────────────────────
    def _toggle_recording(self):
        if self._recording:
            self._stop_recording()
            return
        self.hotkey_field.widget.focus_set()
        self._recording = True
        self._record_mods.clear()
        self.record_btn.configure(text="按下按鍵…", bg=ACCENT)

    def _stop_recording(self):
        if self._recording:
            self._recording = False
            self.record_btn.configure(text=_ui("⏺ 錄製"), bg=BORDER)

    def _on_record_press(self, event):
        if not self._recording:
            return None
        mod = hk.tk_modifier(event.keysym)
        if mod:
            self._record_mods.add(mod)
            return "break"
        key = hk.tk_key(event.keysym)
        if key is None:
            self._set_status(f"⚠ 無法辨識按鍵「{event.keysym}」，請手動輸入", YELLOW)
        else:
            self.hotkey_field.set(hk.normalize_hotkey("+".join([*self._record_mods, key])))
        self._stop_recording()
        return "break"

    def _on_record_release(self, event):
        self._record_mods.discard(hk.tk_modifier(event.keysym))

    # ── 新增 / 刪除 ────────────────────────────────────────
    def _add_shortcut(self):
        self._stop_recording()
        proc = self.proc_field.get()
        raw = self.hotkey_field.get()
        if not proc:
            messagebox.showwarning("缺少資料", f"請輸入進程名稱（{PROC_HINT}）")
            return
        if not raw:
            messagebox.showwarning("缺少資料", f"請輸入快捷鍵（{HOTKEY_HINT}）")
            return
        if core.is_protected(proc):
            messagebox.showerror("系統關鍵進程",
                                 f"終止「{proc}」會導致系統當機或強制登出，因此不允許綁定。")
            return
        try:
            hotkey = hk.normalize_hotkey(raw)
        except hk.HotkeyError as e:
            messagebox.showerror("快捷鍵錯誤", f"{e}")
            return
        if hotkey in self.shortcuts:
            messagebox.showwarning("重複", f"快捷鍵「{hotkey}」已被使用，請換一個。")
            return
        if hk.is_risky(hotkey) and not messagebox.askyesno(
                "容易誤觸", f"「{hotkey}」平常打字就會按到，每次都會終止「{proc}」。\n\n確定要使用嗎？"):
            return
        try:
            self._register(hotkey)
        except hk.HotkeyError as e:
            log.warning("register %s failed: %s", hotkey, e)
            messagebox.showerror("快捷鍵錯誤", f"無法註冊快捷鍵「{hotkey}」:\n{e}")
            return
        self.shortcuts[hotkey] = proc
        self.kill_counts[hotkey] = 0
        log.info("added %s -> %s", hotkey, proc)
        self.proc_field.set("")
        self.hotkey_field.set("")
        self._refresh_tree()
        if self._save():
            self._set_status(f"✅ 已新增  {hotkey}  →  {proc}", GREEN)

    def _delete_shortcut(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("提示", "請先選取要刪除的項目")
            return
        for hotkey in selected:
            try:
                self.backend.unregister(hotkey)
            except hk.HotkeyError as e:
                log.warning("unregister %s failed: %s", hotkey, e)
            for table in (self.shortcuts, self.kill_counts, self.failed, self.lost):
                table.pop(hotkey, None)
            log.info("deleted %s", hotkey)
        self._refresh_tree()
        if self._save():
            self._set_status(f"🗑 已刪除 {len(selected)} 個快捷鍵", YELLOW)

    # ── 快捷鍵與終止 ───────────────────────────────────────
    def _register(self, hotkey):
        self.backend.register(hotkey, lambda: self._on_hotkey(hotkey))

    def _register_all_hotkeys(self):
        for hotkey in self.shortcuts:
            try:
                self._register(hotkey)
            except hk.HotkeyError as e:
                self.failed[hotkey] = str(e)
                log.error("register %s failed: %s", hotkey, e)
        if self.failed:
            self._show_ready()

    def _on_hotkey(self, hotkey):
        """由後端執行緒呼叫，只做最少的事就返回。"""
        if self._recording or not self._debounce.accept(hotkey):
            return
        proc = self.shortcuts.get(hotkey)
        if proc:
            log.info("hotkey %s -> %s", hotkey, proc)
            self._start_kill(hotkey, proc)

    def _manual_kill(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("提示", "請先在列表中選取一個項目")
            return
        for hotkey in selected:
            self._start_kill(hotkey, self.shortcuts[hotkey])

    def _start_kill(self, hotkey, proc):
        threading.Thread(target=_kill_worker, args=(self._ui_queue, hotkey, proc),
                         name="killer", daemon=True).start()

    def _on_killed(self, hotkey, proc, result):
        count = len(result.killed)
        if count:
            text, color = f"⚡ 已終止 {count} 個「{proc}」", GREEN
            if result.denied or result.errors:
                text += f"，{len(result.denied) + len(result.errors)} 個失敗"
                color = YELLOW
        elif result.protected:
            text, color = f"🔒 「{proc}」是系統關鍵進程，拒絕終止", YELLOW
        elif result.denied:
            who = "系統管理員" if core.IS_WINDOWS else "root"
            text, color = f"🔒 無法終止「{proc}」— 請以{who}身分執行", YELLOW
        elif result.errors:
            text, color = f"⚠ 無法終止「{proc}」：{result.errors[0]}", YELLOW
        else:
            text, color = f"🔍 找不到執行中的「{proc}」", TEXT_DIM
        self._set_status(text, color)
        if count and hotkey in self.shortcuts:    # 終止期間可能已被使用者刪除
            self.kill_counts[hotkey] = self.kill_counts.get(hotkey, 0) + count
            self._refresh_tree()
            self._save()
        self._rescan.set()

    # ── 背景工作 ───────────────────────────────────────────
    def _on_scanned(self, names):
        self.running = names
        self._refresh_tree()

    def _poll_ui_queue(self):
        while True:
            try:
                kind, *args = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                {"scanned": self._on_scanned, "killed": self._on_killed}[kind](*args)
            except Exception:
                log.exception("handling %s failed", kind)
        self.root.after(50, self._poll_ui_queue)

    def _refresh_backend(self):
        try:
            lost = self.backend.refresh() or {}
            if lost != self.lost:
                self.lost = lost
                self._refresh_tree()
                self._show_ready()
        except Exception:
            log.exception("backend refresh failed")
        self.root.after(2000, self._refresh_backend)

    # ── 列表 ───────────────────────────────────────────────
    def _refresh_tree(self):
        """以快捷鍵作為列 ID 就地更新，保留選取與捲動位置。"""
        running = {core.normalize_name(n) for n in self.running}
        for item in self.tree.get_children():
            if item not in self.shortcuts:
                self.tree.delete(item)
        for hotkey, proc in self.shortcuts.items():
            if hotkey in self.failed or hotkey in self.lost:
                state, tags = "快捷鍵無效", ("failed",)
            else:
                state = "● 執行中" if core.normalize_name(proc) in running else "○ 未執行"
                tags = ()
            values = (proc, hotkey, state, self.kill_counts.get(hotkey, 0))
            if self.tree.exists(hotkey):
                self.tree.item(hotkey, values=values, tags=tags)
            else:
                self.tree.insert("", tk.END, iid=hotkey, values=values, tags=tags)

    def _explain_failure(self):
        for hotkey in self.tree.selection():
            reason = self.failed.get(hotkey) or self.lost.get(hotkey)
            if reason:
                self._set_status(f"⚠ {hotkey}：{reason}", YELLOW)
                break

    # ── 狀態列 ─────────────────────────────────────────────
    def _set_status(self, text, color=GREEN):
        self.status_label.configure(text=_ui(text), fg=color)
        if self._status_timer:    # 取消前一則訊息的計時，避免新訊息被提早清掉
            self.root.after_cancel(self._status_timer)
        self._status_timer = self.root.after(4000, self._show_ready)

    def _show_ready(self):
        if self.backend.warning and isinstance(self.backend, hk.NullBackend):
            text, color = "快捷鍵無法使用，僅能手動終止", YELLOW
        elif self.failed or self.lost:
            text, color = f"⚠ {len({*self.failed, *self.lost})} 個快捷鍵註冊失敗", YELLOW
        else:
            text, color = READY_TEXT, GREEN
        self.status_label.configure(text=_ui(text), fg=color)

    # ── 結束 ───────────────────────────────────────────────
    def on_closing(self):
        self._closing.set()
        self._rescan.set()
        self._scanner.join(3)
        try:
            self.backend.close()
        except Exception:
            log.exception("backend close failed")
        log.info("shutdown")
        self.root.destroy()


def run():
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"無法開啟視窗：{e}", file=sys.stderr)
        return 1
    config_file = core.config_path()
    instance = core.SingleInstance(os.path.join(os.path.dirname(config_file),
                                                "process_killer.lock"))
    if not instance.acquire():
        root.withdraw()
        messagebox.showinfo("Process Killer", "程式已經在執行中。")
        root.destroy()
        return 1
    backend = hk.create_backend()
    log.info("started: admin=%s backend=%s config=%s",
             core.is_admin(), backend.description, config_file)
    app = ProcessKillerApp(root, backend, config_file)
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    root.mainloop()
    del app, root, backend
    gc.collect()    # 趁還在主執行緒時回收 Tk
    return 0
