param(
  [string]$Version = "",
  [switch]$SkipPortable
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktopDir = Resolve-Path (Join-Path $scriptDir "..")
$releaseDir = Join-Path $desktopDir "release"
$unpackedDir = Join-Path $releaseDir "win-unpacked"
$issPath = Join-Path $desktopDir "build\inno\eve-industrial-assistant.iss"

if (-not $Version) {
  $pkg = Get-Content (Join-Path $desktopDir "package.json") -Raw -Encoding UTF8 | ConvertFrom-Json
  $Version = [string]$pkg.version
}
$Version = $Version.Trim().TrimStart("v", "V")
if (-not $Version) {
  throw "无法确定版本号，请传入 -Version 参数或检查 desktop-electron/package.json"
}

$mainExe = Join-Path $unpackedDir "EVE Industrial Assistant.exe"
if (-not (Test-Path $mainExe)) {
  throw "未找到解包后的主程序: $mainExe（请先运行 electron-builder --win --dir）"
}
if (-not (Test-Path $issPath)) {
  throw "未找到 Inno Setup 脚本: $issPath"
}

$iscc = $null
$cmd = Get-Command iscc -ErrorAction SilentlyContinue
if ($cmd) {
  $iscc = $cmd.Source
}
if (-not $iscc) {
  foreach ($candidate in @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
  )) {
    if (Test-Path $candidate) {
      $iscc = $candidate
      break
    }
  }
}
if (-not $iscc) {
  throw "未找到 Inno Setup 6 (ISCC.exe)。请先安装 Inno Setup 6（如: choco install innosetup -y）。"
}

Write-Output "使用 Inno Setup 编译器: $iscc"
Write-Output "打包版本: $Version"
& $iscc "/DMyAppVersion=$Version" "/DSourceDir=$unpackedDir" "/DOutputDir=$releaseDir" $issPath
if ($LASTEXITCODE -ne 0) {
  throw "ISCC 编译失败，退出码: $LASTEXITCODE"
}

$setupExe = Join-Path $releaseDir "EVE-Industrial-Assistant-$Version-x64.exe"
if (-not (Test-Path $setupExe)) {
  throw "未生成预期安装包: $setupExe"
}
Write-Output "已生成 Inno Setup 安装包: $setupExe"

if (-not $SkipPortable) {
  $portableZip = Join-Path $releaseDir "EVE-Industrial-Assistant-$Version-x64-portable.zip"
  if (Test-Path $portableZip) {
    Remove-Item $portableZip -Force
  }
  $sevenZip = $null
  $szCmd = Get-Command 7z -ErrorAction SilentlyContinue
  if ($szCmd) {
    $sevenZip = $szCmd.Source
  }
  if (-not $sevenZip) {
    foreach ($candidate in @(
      "C:\Program Files\7-Zip\7z.exe",
      "C:\Program Files (x86)\7-Zip\7z.exe"
    )) {
      if (Test-Path $candidate) {
        $sevenZip = $candidate
        break
      }
    }
  }
  if ($sevenZip) {
    Write-Output "使用 7-Zip 多线程打包便携版: $sevenZip"
    & $sevenZip a -tzip -mx=5 -mmt=on $portableZip (Join-Path $unpackedDir "*") | Out-Null
    if ($LASTEXITCODE -ne 0) {
      throw "7z 打包便携版失败，退出码: $LASTEXITCODE"
    }
  } else {
    Compress-Archive -Path (Join-Path $unpackedDir "*") -DestinationPath $portableZip -CompressionLevel Fastest
  }
  if (-not (Test-Path $portableZip)) {
    throw "未生成预期便携版压缩包: $portableZip"
  }
  Write-Output "已生成便携免安装版: $portableZip"
}
