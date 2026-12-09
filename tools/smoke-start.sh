#!/usr/bin/env bash
# 启动冒烟检查：确认应用能真正起来，而不是编译通过就完事。
#
# 为什么需要这一步：DI 注册缺失、容器校验失败这类问题，编译期看不到、
# 单元测试也不启动应用，只在真正构造 ServiceProvider 时抛异常——
# 表现为「进程起来立刻退出，一个窗口都没有」。2026-12-09 真的踩过一次。
#
# 判据：进程在 8 秒后仍然存活（退出码 124）。提前退出或报错都算失败。
set -u

DOTNET='/mnt/c/Users/Nightwatchman/AppData/Local/Microsoft/dotnet-eve/dotnet.exe'
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/Eve.Desktop/bin/Debug/net11.0"

if [ ! -f "$BIN/EveMerchant.dll" ]; then
  echo '启动冒烟：找不到 EveMerchant.dll，先 dotnet build' >&2
  exit 1
fi

export EVE_DATA_DIR='C:/Users/Nightwatchman/Desktop/EVE-Online-Industrial-Assistant'
LOG="$(mktemp)"

# Windows 的 dotnet.exe 不认 /mnt/c 路径，必须 cd 进目录后用文件名。
( cd "$BIN" && timeout 8 "$DOTNET" EveMerchant.dll ) > "$LOG" 2>&1
CODE=$?

# 124 = 超时被杀 = 这 8 秒里一直在运行，正是要的结果。
if [ "$CODE" -eq 124 ]; then
  echo '启动冒烟：通过（进程存活 8 秒）'
  rm -f "$LOG"
  exit 0
fi

echo "启动冒烟：失败（退出码 $CODE，预期 124）" >&2
grep -aE 'Unhandled|Exception|Unable to resolve|not able to be constructed' "$LOG" | head -5 >&2
rm -f "$LOG"
exit 1