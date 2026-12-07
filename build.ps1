<#
.SYNOPSIS
    编译 EveMerchant 解决方案。
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\build.ps1
    powershell -ExecutionPolicy Bypass -File .\build.ps1 -Configuration Release -Test
#>
[CmdletBinding()]
param(
    [ValidateSet("Debug", "Release")]
    [string]$Configuration = "Debug",

    [switch]$Test
)

. (Join-Path $PSScriptRoot "tools\dev\common.ps1")

$dotnet = Resolve-EveDotnet
$root = Get-EveRepoRoot

Write-Host "== dotnet: $dotnet"
Write-Host "== 方案:   $root\EveMerchant.sln"
Write-Host "== 配置:   $Configuration"

Push-Location $root
try {
    & $dotnet build "EveMerchant.sln" -c $Configuration
    if ($LASTEXITCODE -ne 0) {
        throw "构建失败（dotnet build 退出码 $LASTEXITCODE）"
    }

    if ($Test) {
        & $dotnet test "EveMerchant.sln" -c $Configuration --no-build
        if ($LASTEXITCODE -ne 0) {
            throw "测试失败（dotnet test 退出码 $LASTEXITCODE）"
        }
    }

    Write-Host ""
    Write-Host "完成。运行：powershell -ExecutionPolicy Bypass -File .\run.ps1" -ForegroundColor Green
}
finally {
    Pop-Location
}
