#!/usr/bin/env bash
# 安裝 / 解除安裝 Process Killer（僅限目前使用者，不需 root）
set -euo pipefail

src_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bin_dir="$HOME/.local/bin"
app_dir="$HOME/.local/share/applications"
bin_path="$bin_dir/process-killer"
desktop_path="$app_dir/process-killer.desktop"

case "${1:-}" in
    "") ;;
    --uninstall)
        rm -f -- "$bin_path" "$desktop_path"
        echo "已解除安裝（設定檔與日誌保留）"
        exit 0
        ;;
    *)
        echo "用法: $0 [--uninstall]" >&2
        exit 2
        ;;
esac

for file in ProcessKiller process-killer.desktop; do
    if [[ ! -f "$src_dir/$file" ]]; then
        echo "找不到 $src_dir/$file" >&2
        exit 1
    fi
done

mkdir -p "$bin_dir" "$app_dir"
install -m 755 "$src_dir/ProcessKiller" "$bin_path"

# Exec 依 Desktop Entry 規格加上引號並跳脫特殊字元
exec_value="$bin_path"
exec_value="${exec_value//\\/\\\\\\\\}"
exec_value="${exec_value//\"/\\\\\"}"
exec_value="${exec_value//\`/\\\\\`}"
exec_value="${exec_value//\$/\\\\\$}"
exec_value="${exec_value//%/%%}"
while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$line" == "Exec=@EXEC@" ]]; then
        printf 'Exec="%s"\n' "$exec_value"
    else
        printf '%s\n' "$line"
    fi
done < "$src_dir/process-killer.desktop" > "$desktop_path"

echo "已安裝到 $bin_path"
