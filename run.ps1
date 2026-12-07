<#
.SYNOPSIS
    启动已编译的桌面应用（不发布、不自包含）。
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\run.ps1
    powershell -ExecutionPolicy Bypass -File .\run.ps1 -Configuration Release
#>
[CmdletBinding()]
param(
    [ValidateSet("Debug", "Release")]
    [string]$Configuration = "Debug"
)

. (Join-Path $PSScriptRoot "tools\dev\common.ps1")

$exe = Get-EveAppExe $Configuration

# SDK 是用户级安装（不在系统 PATH），框架依赖版 exe 需要知道运行时位置。
$dotnet = Resolve-EveDotnet
$dotnetRoot = Split-Path -Parent $dotnet
if (Test-Path -LiteralPath (Join-Path $dotnetRoot "shared")) {
    $env:DOTNET_ROOT = $dotnetRoot
    $env:DOTNET_ROOT_X64 = $dotnetRoot
}

if (-not (Test-Path -LiteralPath $exe)) {
    Write-Host "还没编译（缺少 $exe），先执行 build.ps1。" -ForegroundColor Yellow
    & (Join-Path $PSScriptRoot "build.ps1") -Configuration $Configuration
    if ($LASTEXITCODE -ne 0) { throw "构建失败" }
}

Write-Host "启动 $exe"
Start-Process -FilePath $exe
