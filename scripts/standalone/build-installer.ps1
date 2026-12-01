<#
.SYNOPSIS
    构建 Windows MSI 安装包与便携包。

.DESCRIPTION
    使用 PyInstaller onedir 模式构建 GUI，避免单文件自解压结构触发安全软件误报。
    随后通过 WiX 生成当前用户安装的 MSI，并输出 SHA256 校验值。

.EXAMPLE
    pwsh -File .\scripts\standalone\build-installer.ps1
#>
[CmdletBinding()]
param(
    [string]$Version = '',
    [string]$Python = '',
    [switch]$SkipFrontend
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$dist = Join-Path $root 'dist'
$buildRoot = Join-Path $root 'build\installer'
$onedir = Join-Path $dist 'devpulse-onedir'

function Step([string]$text) { Write-Host "`n>> $text" -ForegroundColor Cyan }
function Ok([string]$text) { Write-Host "   $text" -ForegroundColor Green }

Push-Location $root
try {
    if (-not $Version) {
        $Version = (Get-Content (Join-Path $root 'frontend\package.json') -Raw | ConvertFrom-Json).version
    }
    if ($Version -notmatch '^\d+\.\d+\.\d+$') {
        throw "版本号必须为 x.y.z：$Version"
    }
    Ok "版本 $Version"

    if (-not $Python) {
        $venvPy = Join-Path $root '.venv\Scripts\python.exe'
        $Python = if (Test-Path $venvPy) { $venvPy } else { 'python' }
    }
    & $Python -c "import PyInstaller" 2>$null
    if ($LASTEXITCODE -ne 0) {
        & $Python -m pip install --quiet pyinstaller
    }
    Ok "Python $Python"

    if (-not $SkipFrontend) {
        Step '构建前端'
        Push-Location (Join-Path $root 'frontend')
        try {
            npm run build
            if ($LASTEXITCODE -ne 0) { throw '前端构建失败' }
        }
        finally {
            Pop-Location
        }
        Ok '前端构建完成'
    }

    Step '构建目录式程序'
    & $Python -m PyInstaller --noconfirm --clean `
        (Join-Path $PSScriptRoot 'devpulse-onedir.spec')
    if ($LASTEXITCODE -ne 0) {
        throw 'PyInstaller 构建失败'
    }
    if (-not (Test-Path (Join-Path $onedir 'devpulse.exe'))) {
        throw "未找到目录式产物：$onedir"
    }
    Ok "程序目录 $onedir"

    Step '准备 WiX'
    $wixDir = Join-Path $buildRoot 'wix314'
    $wixArchive = Join-Path $buildRoot 'wix314-binaries.zip'
    New-Item -ItemType Directory -Force -Path $buildRoot | Out-Null
    if (-not (Test-Path (Join-Path $wixDir 'candle.exe'))) {
        if (-not (Test-Path $wixArchive)) {
            Invoke-WebRequest `
                -Uri 'https://github.com/wixtoolset/wix3/releases/download/wix3141rtm/wix314-binaries.zip' `
                -OutFile $wixArchive
        }
        Expand-Archive -LiteralPath $wixArchive -DestinationPath $wixDir -Force
    }
    Ok 'WiX 3.14.1 就绪'

    Step '生成 MSI'
    $harvest = Join-Path $buildRoot 'appfiles.wxs'
    $wixobjDir = Join-Path $buildRoot 'obj'
    New-Item -ItemType Directory -Force -Path $wixobjDir | Out-Null
    & (Join-Path $wixDir 'heat.exe') dir $onedir `
        -cg AppFiles -dr INSTALLFOLDER -gg -g1 -sfrag -srd -sreg `
        -var var.SourceDir -out $harvest
    if ($LASTEXITCODE -ne 0) { throw 'WiX heat 失败' }

    & (Join-Path $wixDir 'candle.exe') -nologo `
        "-dSourceDir=$onedir" "-dProductVersion=$Version" `
        -out "$wixobjDir\" `
        (Join-Path $PSScriptRoot 'devpulse-installer.wxs') $harvest
    if ($LASTEXITCODE -ne 0) { throw 'WiX candle 失败' }

    $msi = Join-Path $dist "devpulse-$Version-x64.msi"
    & (Join-Path $wixDir 'light.exe') -nologo -sval -b $onedir `
        -out $msi `
        (Join-Path $wixobjDir 'devpulse-installer.wixobj') `
        (Join-Path $wixobjDir 'appfiles.wixobj')
    if ($LASTEXITCODE -ne 0) { throw 'WiX light 失败' }
    Ok "MSI $msi"

    Step '生成便携包'
    $portable = Join-Path $dist "devpulse-$Version-portable.tar.gz"
    & tar -czf $portable -C $dist (Split-Path -Leaf $onedir)
    if ($LASTEXITCODE -ne 0) { throw '便携包生成失败' }
    Ok "便携包 $portable"

    Step '生成校验值'
    foreach ($file in @($msi, $portable)) {
        $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
        $name = Split-Path -Leaf $file
        [System.IO.File]::WriteAllText(
            "$file.sha256",
            "$hash  $name`n",
            (New-Object System.Text.UTF8Encoding($false))
        )
        Ok "$name  $hash"
    }
}
finally {
    Pop-Location
}
