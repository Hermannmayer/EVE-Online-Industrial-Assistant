<#
.SYNOPSIS
    发布为 self-contained win-x64 单目录（用户机器不需要装 .NET），默认输出到 artifacts\app。
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\publish.ps1
#>
[CmdletBinding()]
param(
    [string]$OutputDir = "artifacts\app",

    [switch]$SkipReadyToRun
)

. (Join-Path $PSScriptRoot "tools\dev\common.ps1")

$dotnet = Resolve-EveDotnet
$root = Get-EveRepoRoot
$out = Join-Path $root $OutputDir

$arguments = @(
    "publish",
    (Join-Path $root "src\Eve.Desktop\Eve.Desktop.csproj"),
    "-c", "Release",
    "-r", "win-x64",
    "--self-contained", "true",
    "-o", $out
)

if (-not $SkipReadyToRun) {
    $arguments += "-p:PublishReadyToRun=true"
}

Push-Location $root
try {
    & $dotnet @arguments
    if ($LASTEXITCODE -ne 0) {
        throw "发布失败（退出码 $LASTEXITCODE）"
    }

    Write-Host ""
    Write-Host "已发布到：$out" -ForegroundColor Green
    Write-Host "双击运行：$out\EveMerchant.exe"
}
finally {
    Pop-Location
}
