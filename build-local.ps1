<#
.SYNOPSIS
    EVE 商人助手 (v2 C# / Avalonia) 本地一键构建、打包与运行脚本。
.EXAMPLE
    .\build-local.ps1
    .\build-local.ps1 -Run -Page industry
    .\build-local.ps1 -SelfContained -Test
    .\build-local.ps1 -DataDir "D:\EVE-v1\data" -Run
#>
[CmdletBinding()]
param(
    [switch]$Run = $true,
    [switch]$NoRun,
    [switch]$SelfContained,
    [switch]$Test,
    [string]$DataDir = "",
    [string]$Page = "",
    [string]$Runtime = "win-x64"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " EVE 商人助手 v2 本地一键构建脚本" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# 1. 检查 .NET 11 SDK
$sdks = (& dotnet --list-sdks 2>$null) -join "`n"
if (-not ($sdks -match "11\.0\.")) {
    Write-Host "[错误] 未检测到 .NET 11 SDK（项目 TargetFramework = net11.0）。" -ForegroundColor Red
    Write-Host "当前已安装 SDK：" -ForegroundColor Yellow
    Write-Host $sdks
    exit 1
}
Write-Host "[OK] 已检测到 .NET 11 SDK" -ForegroundColor Green

# 2. 可选：先跑全量测试
if ($Test) {
    Write-Host "[步骤] 运行全量测试 dotnet test EveMerchant.sln ..." -ForegroundColor Yellow
    & dotnet test EveMerchant.sln
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[错误] 测试未通过，已中止发布。" -ForegroundColor Red
        exit $LASTEXITCODE
    }
    Write-Host "[OK] 全部测试通过" -ForegroundColor Green
}

# 3. 执行 dotnet publish
$project = "src/Eve.Desktop/Eve.Desktop.csproj"
$outDir = if ($SelfContained) { "dist/EveMerchant-portable" } else { "dist/EveMerchant-win-x64" }
$scFlag = if ($SelfContained) { "true" } else { "false" }

Write-Host "[步骤] 正在发布成品到 $outDir (SelfContained=$scFlag)..." -ForegroundColor Yellow
$pubArgs = @(
    "publish", $project,
    "-c", "Release",
    "-r", $Runtime,
    "--self-contained", $scFlag,
    "-p:PublishSingleFile=false",
    "-o", $outDir
)

& dotnet @pubArgs
if ($LASTEXITCODE -ne 0) {
    Write-Host "[提示] 常规发布失败，尝试放宽 packages.lock.json 校验重试..." -ForegroundColor Yellow
    & dotnet @($pubArgs + "-p:RestoreLockedMode=false")
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[错误] 发布失败，请检查上方编译报错。" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

# 4. 创建 portable.flag（便携数据目录在 exe 同级）
$flagPath = Join-Path $outDir "portable.flag"
if (-not (Test-Path $flagPath)) {
    New-Item -ItemType File -Path $flagPath -Force | Out-Null
}

$exePath = Join-Path (Resolve-Path $outDir) "EveMerchant.exe"
Write-Host "[成功] 成品已生成：$exePath" -ForegroundColor Green

# 5. 自动启动成品看界面
if ($Run -and -not $NoRun) {
    if (-not [string]::IsNullOrWhiteSpace($DataDir)) {
        $env:EVE_DATA_DIR = $DataDir
        Write-Host "[数据] 已挂接外部数据目录：$DataDir" -ForegroundColor Cyan
    }

    $runArgs = @()
    if (-not [string]::IsNullOrWhiteSpace($Page)) {
        $runArgs += "--page"
        $runArgs += $Page
    }

    Write-Host "[启动] 正在打开 EveMerchant.exe ..." -ForegroundColor Cyan
    $proc = if ($runArgs.Count -gt 0) {
        Start-Process -FilePath $exePath -ArgumentList $runArgs -WorkingDirectory (Split-Path $exePath) -PassThru
    } else {
        Start-Process -FilePath $exePath -WorkingDirectory (Split-Path $exePath) -PassThru
    }

    Start-Sleep -Seconds 3
    if ($proc.HasExited) {
        Write-Host "[警告] 程序在 3 秒内退出（退出码 $($proc.ExitCode)），检查最新日志：" -ForegroundColor Red
        $crashDir = Join-Path (Split-Path $exePath) "crashes"
        $logDir = Join-Path (Split-Path $exePath) "logs"
        foreach ($dir in @($crashDir, $logDir)) {
            if (Test-Path $dir) {
                $latest = Get-ChildItem $dir -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
                if ($latest) {
                    Write-Host "--- $($latest.FullName) ---" -ForegroundColor Yellow
                    Get-Content $latest.FullName -Tail 30
                }
            }
        }
        exit $proc.ExitCode
    }
    Write-Host "[OK] 进程运行正常 (PID=$($proc.Id))" -ForegroundColor Green
}
