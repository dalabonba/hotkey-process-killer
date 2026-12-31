# ⚡ Process Killer — 自訂快捷鍵進程終結器

程式卡死、遊戲關不掉時，按一下快捷鍵就能強制關閉。支援 Windows 與 Linux。

## 🖼️截圖

**Windows**

![Windows 版畫面](img/screenshot-windows.png)

<details>
<summary>Linux 版畫面</summary>

![Linux 版畫面](img/screenshot-linux.png)

</details>

---

## 🚀 下載與安裝

到 [最新版本](https://github.com/dalabonba/hotkey-process-killer/releases/latest) 下載：

| 系統 | 檔案 |
|------|------|
| Windows 10 / 11（64 位元） | `ProcessKiller.exe` |
| Linux（x86_64） | `ProcessKiller-linux-x86_64.tar.gz` |

### Windows

1. 將 `ProcessKiller.exe` 放到一個專用資料夾中
2. 直接執行，不需要安裝
   - 設定會存在同一個資料夾的 `config.json`

**更新版本**：關閉程式，用新的 `ProcessKiller.exe` 蓋掉舊的即可，設定會保留。

> [!TIP]
> 程式沒有數位簽章，第一次執行時 Windows 可能顯示「已保護您的電腦」。確認檔案是從本專案的 release 下載後，點「其他資訊」→「仍要執行」。

### Linux

解壓縮並安裝（安裝到使用者目錄，不需要 root）：

```bash
tar -xzf ProcessKiller-linux-x86_64.tar.gz
cd ProcessKiller-linux-x86_64
./install.sh
```

之後從應用程式選單開啟「Process Killer」，或執行 `~/.local/bin/process-killer`。使用 Wayland 桌面時，請先看 [Linux 快捷鍵設定](#-linux-快捷鍵x11-與-wayland)。

- **更新版本**：下載新版後再執行一次 `./install.sh`，設定會保留
- **解除安裝**：`./install.sh --uninstall`（保留設定檔）

---

## 📖 使用方法

1. **選程式**：從「進程名稱」下拉選單挑選執行中的程式，或自己輸入
2. **設快捷鍵**：按「錄製」，再直接按下想用的組合鍵
3. **按「新增」**：完成，之後按快捷鍵就會強制關閉該程式

使用時請讓 Process Killer 保持開啟（可以縮到最小），關閉視窗後快捷鍵就不會作用。

> [!WARNING]
> 強制關閉不會詢問是否存檔，**未儲存的內容會遺失**。

---

## ✨ 功能

| 功能 | 說明 |
|------|------|
| 自訂快捷鍵 | 為任意進程綁定快捷鍵，可直接錄製 |
| 進程選單 | 從下拉選單挑選執行中的進程 |
| 即時狀態 | 每 3 秒自動偵測進程是否執行中 |
| 手動終止 | 選取列表項目後點「立刻手動終止」 |
| 終止計數 | 記錄每個快捷鍵終止了幾個進程，重新開啟後保留 |
| 防止誤觸 | 按住不放只觸發一次；打字用的單一按鍵會先詢問 |
| 系統保護 | 關鍵系統進程無法綁定或終止 |
| 失敗提示 | 快捷鍵註冊失敗時，狀態欄顯示「快捷鍵無效」，點選可看原因 |
| 命令列 | 可用指令終止進程，見 [命令列用法](#-命令列用法) |

---

## ⌨ 快捷鍵格式範例

不想用錄製時，也可以手動輸入：

```
F8
shift+F9
ctrl+shift+k
ctrl+alt+j
```

- 大小寫與順序不影響（`Shift+Ctrl+K` 等同 `ctrl+shift+k`）
- 可用的修飾鍵：`ctrl`、`alt`、`shift`、`win`

---

## ❓ 常見問題

**按快捷鍵沒有反應？**

- 確認 Process Killer 還開著，且該項目的狀態不是「快捷鍵無效」
- Windows：目標程式若以管理員身分執行，Process Killer 也要以管理員身分執行
- 換一組快捷鍵試試，可能與其他程式衝突；`Ctrl+Alt+Delete` 這類系統保留鍵無法使用

**顯示「無法終止」？**

- Windows：在 `ProcessKiller.exe` 按右鍵 →「以系統管理員身分執行」
- Linux：一般使用者只能終止自己的進程

**顯示「找不到執行中的進程」？**

- 名稱要完整，建議從下拉選單挑選。Windows 的 `.exe` 可以省略，Linux 名稱沒有 `.exe`

**防毒軟體跳出警告？**

- 本程式會監聽快捷鍵並終止進程，又沒有數位簽章，可能被誤判。原始碼與打包過程都公開在本專案，可自行檢查或打包

**還是有問題？**

- 請到 [Issues](https://github.com/dalabonba/hotkey-process-killer/issues) 回報，並附上日誌檔 `process_killer.log`（內容包含您設定的進程名稱與快捷鍵）

| 檔案 | Windows | Linux |
|------|------|------|
| 設定檔 | 執行檔旁的 `config.json` | `~/.config/process-killer/config.json` |
| 日誌檔 | 執行檔旁的 `process_killer.log` | `~/.local/state/process-killer/process_killer.log` |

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
- Windows 版沒有主控台視窗，不會顯示文字，但 `ProcessKiller.exe --kill chrome` 仍可使用
- 不帶任何參數時開啟圖形介面

---

> [!NOTE]
> ### 📢揭露
> 功能實現：Claude（Anthropic）& Github Copilot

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
- 執行檔使用系統內建的 X11、fontconfig、freetype 程式庫，一般桌面版 Linux 都已具備。
- Linux 若有設定 `XDG_CONFIG_HOME` / `XDG_STATE_HOME`，設定檔與日誌會改放到對應目錄。
- 不使用 UPX 壓縮：只能再省約 1 MB，卻容易被防毒軟體誤判。
- 在 commit 訊息加上 `[build]`，GitHub Actions 會打包但不發佈。

### 發佈新版

不需要修改程式碼，版本號會自動寫進程式。擇一即可，約 3 分鐘完成：

- **一鍵發佈**：[Actions 頁面](https://github.com/dalabonba/hotkey-process-killer/actions/workflows/build.yml) → **Run workflow** → 填入版本號（例: `2.0.1`）→ 按綠色按鈕
- **網頁建立 release**：標籤填 `v2.0.1` 並發佈，兩個平台的檔案會自動附上

測試或打包失敗時不會附上檔案，避免發佈壞掉的版本。
