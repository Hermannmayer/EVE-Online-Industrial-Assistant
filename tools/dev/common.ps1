# 公共函数：定位 .NET SDK、统一工作目录。被 build.ps1 / run.ps1 / publish.ps1 / test.ps1 调用。

$ErrorActionPreference = "Stop"

function Resolve-EveDotnet {
    # 优先用仓库自带的用户级 SDK（无需管理员装的 .NET 11），再退回系统安装。
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Microsoft\dotnet-eve\dotnet.exe"),
        (Join-Path $env:ProgramFiles "dotnet\dotnet.exe")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }

    $command = Get-Command dotnet -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    throw "找不到 dotnet。请先安装 .NET 11 SDK（见 docs/dev/v2-dotnet-environment.md）。"
}

function Get-EveRepoRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
}

function Get-EveAppExe([string]$Configuration) {
    return (Join-Path (Get-EveRepoRoot) ("src\Eve.Desktop\bin\" + $Configuration + "\net11.0\EveMerchant.exe"))
}
