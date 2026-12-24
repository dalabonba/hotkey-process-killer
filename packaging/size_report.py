"""列出執行檔內占用空間最多的項目。用法: python packaging/size_report.py dist/ProcessKiller"""
import collections
import os
import sys

from PyInstaller.archive.readers import CArchiveReader

path = sys.argv[1]
archive = CArchiveReader(path)
print(f"{path}: {os.path.getsize(path):,} bytes")
for name, entry in sorted(archive.toc.items(), key=lambda kv: -kv[1][1])[:25]:
    print(f"{entry[1]:>10,}  {name}")
modules = collections.Counter()
for name, entry in archive.open_embedded_archive("PYZ.pyz").toc.items():
    modules[name.split(".")[0]] += entry[2]
print("PYZ:", ", ".join(f"{n} {s // 1024}K" for n, s in modules.most_common(30)))
