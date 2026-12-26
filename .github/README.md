# ⚡ Process Killer — 自訂快捷鍵進程終結器

## 🖼️截圖

![alt text](img/screenshot.png)

---

## 🚀 第一次使用

支援 Windows 與 Linux（X11 / Wayland）。

### Windows

1. 下載最新 [release](https://github.com/dalabonba/hotkey_process_killer/releases) 中的 `ProcessKiller.exe`
2. 將 `ProcessKiller.exe` 放到一個專用資料夾中
3. 直接執行 `ProcessKiller.exe`
   - 程式會在同一個資料夾中自動建立 `config.json`

之後每次使用，直接執行資料夾中的 `ProcessKiller.exe` 即可。

### Linux

1. 下載最新 [release](https://github.com/dalabonba/hotkey_process_killer/releases) 中的 `ProcessKiller-linux-x86_64.tar.gz`
2. 解壓縮並安裝（安裝到使用者目錄，不需要 root）：

```bash
tar -xzf ProcessKiller-linux-x86_64.tar.gz
cd ProcessKiller-linux-x86_64
./install.sh
```

3. 從應用程式選單開啟「Process Killer」，或執行 `~/.local/bin/process-killer`

- 執行檔使用系統內建的 X11、fontconfig、freetype 程式庫，一般桌面版 Linux 都已具備
- 解除安裝：`./install.sh --uninstall`（保留設定檔）
- 設定檔：`~/.config/process-killer/config.json`
- 日誌檔：`~/.local/state/process-killer/process_killer.log`
- 若有設定 `XDG_CONFIG_HOME` / `XDG_STATE_HOME`，會改用對應的目錄

---

## 🐧 Linux 快捷鍵：X11 與 Wayland

可用 `echo $XDG_SESSION_TYPE` 查看目前使用的是哪一種。

**X11**：直接可用，不需要 root 或額外設定。

**Wayland**：程式無法向桌面註冊全域快捷鍵，請從下列兩種方式擇一。

方式一：讓程式直接讀取鍵盤裝置（`/dev/input/event*`），需要將使用者加入 `input` 群組，然後**登出再登入**：

```bash
sudo usermod -aG input $USER
```

> [!CAUTION]
> 加入 `input` 群組後，該使用者執行的**任何程式**都能讀取所有鍵盤輸入（包含密碼）。若無法接受此風險，請改用方式二。

方式二：在桌面環境（GNOME、KDE 等）的鍵盤設定中新增「自訂快捷鍵」，指令填入 CLI 指令（建議使用完整路徑）：

```bash
/home/你的帳號/.local/bin/process-killer --kill firefox
```

---

## 💻 命令列用法

```bash
process-killer --kill firefox          # 終止指定進程後結束
process-killer --kill firefox chrome   # 一次終止多個
process-killer --list                  # 列出執行中的進程名稱
process-killer --version               # 顯示版本
```

- `--kill` 的結束代碼：`0` 表示有終止進程，`1` 表示找不到或終止失敗
- 不帶任何參數時開啟圖形介面

---

> [!NOTE]
> ### 📢揭露
> 功能實現：Claude（Anthropic）& Github Copilot

---

## ✨ 功能

| 功能 | 說明 |
|------|------|
| 自訂快捷鍵 | 為任意進程綁定鍵盤快捷鍵 |
| 快捷鍵錄製 | 按「錄製」後直接按下組合鍵即可填入 |
| 進程選單 | 從下拉選單挑選執行中的進程 |
| 重複偵測 | 組合鍵順序不同也視為同一組 |
| 註冊狀態 | 快捷鍵註冊失敗時顯示在狀態欄 |
| 系統保護 | 關鍵系統進程無法綁定或終止 |
| 單一執行個體 | 避免重複開啟造成重複觸發 |
| 日誌輪替 | 日誌檔不會無限增大 |
| 即時狀態 | 每 3 秒自動偵測進程是否執行中 |
| 手動終止 | 選取列表項目後點「立刻手動終止」 |
| 終止計數 | 記錄每個快捷鍵觸發了幾次，重新開啟後保留 |
| 設定儲存 | 關閉後重新開啟，設定依然在 |

---

## ⌨ 快捷鍵格式範例

```
F8
ctrl+shift+k
ctrl+alt+j
shift+F9
win+q
```

- 組合鍵順序不影響（`shift+ctrl+k` 等同 `ctrl+shift+k`）
- 按住不放只會觸發一次

---

> [!WARNING]
> ## ⚠ 注意事項
>
> - **Windows 建議以管理員身分執行**，否則部分進程（如防毒軟體）無法終止
> - Linux 上一般使用者只能終止自己的進程
> - 進程名稱需完整輸入；Windows 上 `.exe` 可省略（`chrome` 或 `chrome.exe` 皆可），Linux 名稱沒有 `.exe`
> - **若快捷鍵與其他程式衝突，請換一個組合**
> - 部分系統保留快捷鍵（例如 `Ctrl+Alt+Delete`）無法被程式攔截，請改用其他組合

---

## 🔧 常見進程名稱參考

### Windows

| 程式 | 進程名稱 |
|------|---------|
| GTAV 強化版 | GTA5_Enhanced.exe |
| Google Chrome | chrome.exe |
| Microsoft Edge | msedge.exe |
| Firefox | firefox.exe |
| Notepad++ | notepad++.exe |
| Discord | Discord.exe |
| Steam | steam.exe |
| Spotify | Spotify.exe |
| 工作管理員 | Taskmgr.exe |

### Linux

| 程式 | 進程名稱 |
|------|---------|
| Google Chrome | chrome |
| Firefox | firefox |
| Discord | Discord |
| Steam | steam |
| Spotify | spotify |

實際名稱依發行版與安裝方式而異，可用下拉選單或 `process-killer --list` 確認。

---

## 🧑‍💻開發者資訊

以下針對開發者與維護者，說明專案資訊

### 環境與相依性

- 作業系統：Windows 11、Linux（X11 / Wayland）
- Python：3.8 以上（CI 使用 Python 3.11）
- 建議使用虛擬環境（`venv`）以避免影響系統環境
- Python 套件（見 `requirements.txt`）：`psutil`，Windows 另需 `keyboard`，Linux 另需 `python-xlib`。打包時需安裝 `pyinstaller`，測試需安裝 `pytest`。

### 專案結構

| 檔案 | 說明 |
|------|------|
| `process_killer.py` | 進入點、命令列 |
| `pk_gui.py` | 圖形介面 |
| `pk_core.py` | 設定與進程處理邏輯 |
| `pk_hotkeys.py` | 各平台的快捷鍵後端 |
| `tests/` | pytest 測試 |

### 在原始碼上開發或執行

Windows：

```powershell
python -m venv .venv
.venv\Scripts\pip install --upgrade pip
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python.exe process_killer.py
```

Linux（需先安裝 tkinter，以下以 Debian / Ubuntu 為例）：

```bash
sudo apt install python3-tk python3-venv
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
.venv/bin/python process_killer.py
```

- Windows 建議以「系統管理員」身分執行（右鍵以系統管理員執行），否則可能無法終止某些受保護的進程。

### 測試

```powershell
.venv\Scripts\pip install pytest
.venv\Scripts\python.exe -m pytest -q
```

Linux 的 GUI / X11 測試需要顯示器，可用 `xvfb` 執行：

```bash
sudo apt install xvfb
.venv/bin/pip install pytest
xvfb-run -a .venv/bin/python -m pytest -q
```

### 打包

在目標作業系統上安裝 `pyinstaller` 後執行（無法跨平台打包）：

```powershell
.venv\Scripts\pip install -r requirements-build.txt
.venv\Scripts\python.exe -m PyInstaller --clean ProcessKiller.spec
```

```bash
.venv/bin/pip install -r requirements-build.txt
.venv/bin/python -m PyInstaller --clean ProcessKiller.spec
```

- 打包後輸出：Windows 為 `dist\ProcessKiller.exe`，Linux 為 `dist/ProcessKiller`。
- Windows 版請將 EXE 放在專用資料夾執行，程式會建立 `config.json` 保存設定。
- 為了縮小檔案，`ProcessKiller.spec` 排除了用不到的模組。新增 import 後若執行檔出現 `ModuleNotFoundError`，請檢查其中的 `excludes`。
- 查看檔案大小組成：`python packaging/size_report.py dist/ProcessKiller`（Windows 加上 `.exe`）。
- 不使用 UPX 壓縮：只能再省約 1 MB，卻容易被防毒軟體誤判。
- 在 commit 訊息加上 `[build]`，GitHub Actions 會打包但不發佈。

### 發佈新版

不需要修改程式碼，版本號會自動寫進程式。擇一即可，約 3 分鐘完成：

- **一鍵發佈**：[Actions 頁面](https://github.com/dalabonba/hotkey-process-killer/actions/workflows/build.yml) → **Run workflow** → 填入版本號（例: `2.0.1`）→ 按綠色按鈕
- **網頁建立 release**：標籤填 `v2.0.1` 並發佈，兩個平台的檔案會自動附上

測試或打包失敗時不會附上檔案，避免發佈壞掉的版本。
