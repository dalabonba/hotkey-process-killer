# -*- mode: python ; coding: utf-8 -*-
# 目標是檔案盡可能小：只留下實際會載入的內容。
# 新增 import 之後若執行檔出現 ModuleNotFoundError，請先檢查下方的 excludes。
import re
import sys
import zipfile

from PyInstaller.utils.hooks import collect_submodules

LINUX = sys.platform.startswith('linux')

# 標準函式庫中會被間接帶入、但本程式用不到的模組
excludes = [
    'ssl', '_ssl', 'hashlib', '_hashlib', 'hmac', 'secrets', 'random',
    'email', 'http', 'urllib', 'smtplib', 'ftplib', 'xml', 'xmlrpc', 'html', 'mimetypes',
    'tarfile', 'zipfile', 'gzip', 'bz2', '_bz2', 'lzma', '_lzma', 'tempfile',
    'decimal', '_decimal', '_pydecimal', 'fractions', 'statistics', 'numbers',
    'asyncio', 'concurrent', 'multiprocessing', 'unittest', 'doctest', 'pydoc', 'pdb', 'bdb',
    'inspect', 'dis', 'pprint', 'pathlib', 'ipaddress', 'calendar', '_strptime', 'csv',
    'dataclasses', 'optparse', 'getopt', 'webbrowser', 'zoneinfo', 'sqlite3', 'curses',
    'typing', 'ast', '_pydatetime', 'tracemalloc', 'quopri',
    'importlib.metadata', 'importlib.resources', 'importlib.readers',
    'unicodedata', 'stringprep', 'pkg_resources', 'setuptools', 'distutils',
    'psutil._psbsd', 'psutil._psosx', 'psutil._pssunos', 'psutil._psaix', 'psutil.tests',
]
hiddenimports = []
if LINUX:
    excludes += ['ctypes', '_ctypes', 'keyboard', 'psutil._pswindows']
    # python-xlib 以動態 import 載入擴充模組，PyInstaller 無法自動偵測；
    # 鍵名表只會用到 latin1 與 miscellany
    hiddenimports = [
        m for m in collect_submodules('Xlib')
        if not re.match(r'Xlib\.(keysymdef\.(?!latin1$|miscellany$)|support\.vms)', m)
    ]
else:
    excludes += ['Xlib', 'psutil._pslinux', 'psutil._psposix',
                 'keyboard._nixkeyboard', 'keyboard._nixmouse', 'keyboard._nixcommon',
                 'keyboard._darwinkeyboard', 'keyboard._darwinmouse']

a = Analysis(
    ['process_killer.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=2,    # 去除 docstring 與 assert
)

# Tcl/Tk 附帶的翻譯、時區、圖片與測試工具。
# Windows 保留 cpXXX 編碼表：Tcl 啟動時需要系統字碼頁（繁中為 cp950）
unused_data = [r'_tcl_data/(msgs|tzdata|opt0\.4|http1\.0)/', r'_tk_data/(msgs|images|demos)/',
               r'(_tcl_data/)?tcl8/(.*/)?(http|tcltest|platform|shell)-', r'.*\.dist-info/',
               # 只在檔案／顏色／字型對話框、列印等功能才會自動載入的腳本
               r'_tk_data/(tkfbox|xmfbox|choosedir|clrpick|fontchooser|mkpsenc|console|'
               r'optMenu|unsupported|megawidget)\.tcl', r'_tcl_data/(clock|safe|parray|history)\.tcl',
               r'_tcl_data/encoding/' + ('' if LINUX else r'(?!cp)')]
if LINUX:
    # 有圖形桌面的 Linux 必備這些程式庫（同 AppImage 的排除清單），用系統的版本相容性也較好；
    # 其餘是只有它們才會用到的相依套件，以及 UTF-8 環境用不到的 CJK 編碼
    unused_binaries = [
        r'lib(X11|xcb|Xau|Xdmcp|fontconfig|freetype|expat|png16|brotli\w*|bz2|z|bsd|md|uuid)[.-]',
        r'.*/_(codecs_\w+|multibytecodec)\.',
    ]
else:
    # Windows 10 起內建 Universal CRT
    unused_binaries = [r'api-ms-win-', r'ucrtbase\.dll']


def keep(toc, patterns):
    regex = re.compile('|'.join(patterns), re.I)
    return [entry for entry in toc if not regex.match(entry[0].replace('\\', '/'))]


a.datas = keep(a.datas, unused_data)
a.binaries = keep(a.binaries, unused_binaries)

# base_library.zip 內含上百種舊式字元編碼；Windows 保留 cpXXX（系統字碼頁）
unused_encodings = re.compile(
    r'encodings/(mac_|iso|koi8|euc_|shift_jis|johab|ptcp|kz1048|tis_620|hp_roman8|palmos|hz|gb|big5'
    + (r'|cp|mbcs|oem' if LINUX else '') + ')')
for dest, path, _ in a.datas:
    if dest == 'base_library.zip':
        with zipfile.ZipFile(path) as z:
            items = [(i, z.read(i)) for i in z.infolist() if not unused_encodings.match(i.filename)]
        with zipfile.ZipFile(path, 'w') as z:
            for info, data in items:
                z.writestr(info, data)

pyz = PYZ(a.pure)

# exe 的「內容 → 詳細資料」；有完整的版本資訊也較不易被防毒軟體懷疑
version_info = None
if sys.platform == 'win32':
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    with open('process_killer.py', encoding='utf-8') as f:
        version = re.search(r'^VERSION = "(.+)"', f.read(), re.M).group(1)
    numbers = tuple(int(n) for n in version.split('.')) + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable('040404B0', [    # 繁體中文、Unicode
                StringStruct('FileDescription', 'Process Killer 快捷鍵進程終結器'),
                StringStruct('ProductName', 'Process Killer'),
                StringStruct('CompanyName', 'dalabonba'),
                StringStruct('OriginalFilename', 'ProcessKiller.exe'),
                StringStruct('FileVersion', version),
                StringStruct('ProductVersion', version),
            ])]),
            VarFileInfo([VarStruct('Translation', [0x0404, 1200])]),
        ])

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ProcessKiller',
    debug=False,
    bootloader_ignore_signals=False,
    strip=LINUX,
    upx=False,    # 只能再省約 1 MB，卻容易被防毒軟體誤判
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=version_info,
)
