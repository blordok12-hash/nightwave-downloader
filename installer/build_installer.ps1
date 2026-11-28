[CmdletBinding()]
param(
    [switch]$SkipAppBuild,
    [switch]$SkipDeno
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root 'dist\Nightwave'

function Find-Ffmpeg {
    $command = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if ($command -and (Test-Path $command.Source)) { return $command.Source }

    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\ffmpeg\bin\ffmpeg.exe'),
        (Join-Path $env:ProgramFiles 'ffmpeg\bin\ffmpeg.exe'),
        'C:\ffmpeg\bin\ffmpeg.exe'
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { return $candidate }
    }
    throw 'ffmpeg.exe was not found. Install it with: winget install Gyan.FFmpeg'
}

function Find-Iscc {
    $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($command -and (Test-Path $command.Source)) { return $command.Source }

    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno\ISCC.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 7\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 7\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 7\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { return $candidate }
    }
    throw 'ISCC.exe was not found. Install Inno Setup 7, then run this script again.'
}

Push-Location $root
try {
    if (-not $SkipAppBuild) {
        Write-Host 'Building Nightwave with PyInstaller...' -ForegroundColor Cyan
        python -m PyInstaller --noconfirm --clean --windowed --name Nightwave `
            --icon 'assets\icon.ico' --add-data 'assets;assets' `
            --collect-all customtkinter app.py
        if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
    }

    if (-not (Test-Path (Join-Path $dist 'Nightwave.exe'))) {
        throw "Build output not found: $dist\Nightwave.exe"
    }

    Write-Host 'Copying ffmpeg, ffprobe and licenses...' -ForegroundColor Cyan
    $ffmpeg = Find-Ffmpeg
    $ffmpegDir = Split-Path $ffmpeg -Parent
    $ffmpegRoot = Split-Path $ffmpegDir -Parent
    Copy-Item (Join-Path $ffmpegDir 'ffmpeg.exe') (Join-Path $dist 'ffmpeg.exe') -Force
    $ffprobe = Join-Path $ffmpegDir 'ffprobe.exe'
    if (Test-Path $ffprobe) {
        Copy-Item $ffprobe (Join-Path $dist 'ffprobe.exe') -Force
    } else {
        Write-Warning 'ffprobe.exe was not found next to ffmpeg.exe.'
    }
    if (Test-Path (Join-Path $ffmpegRoot 'LICENSE')) {
        Copy-Item (Join-Path $ffmpegRoot 'LICENSE') (Join-Path $dist 'ffmpeg-LICENSE.txt') -Force
    }
    if (Test-Path (Join-Path $ffmpegRoot 'README.txt')) {
        Copy-Item (Join-Path $ffmpegRoot 'README.txt') (Join-Path $dist 'ffmpeg-README.txt') -Force
    }

    if (-not $SkipDeno) {
        $denoDir = Join-Path $env:TEMP 'nightwave-deno'
        $deno = Join-Path $denoDir 'deno.exe'
        if (-not (Test-Path $deno)) {
            Write-Host 'Downloading the Deno JavaScript runtime...' -ForegroundColor Cyan
            $zip = Join-Path $env:TEMP 'nightwave-deno.zip'
            Invoke-WebRequest -Uri 'https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip' -OutFile $zip -UseBasicParsing
            Remove-Item -Recurse -Force $denoDir -ErrorAction SilentlyContinue
            Expand-Archive -Path $zip -DestinationPath $denoDir -Force
        }
        Copy-Item $deno (Join-Path $dist 'deno.exe') -Force

        $denoLicense = Join-Path $denoDir 'LICENSE.md'
        if (-not (Test-Path $denoLicense)) {
            Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/denoland/deno/main/LICENSE.md' -OutFile $denoLicense -UseBasicParsing
        }
        Copy-Item $denoLicense (Join-Path $dist 'deno-LICENSE.txt') -Force
    }

    Copy-Item (Join-Path $root 'README.md') (Join-Path $dist 'README.md') -Force
    Copy-Item (Join-Path $root 'THIRD_PARTY_NOTICES.txt') (Join-Path $dist 'THIRD_PARTY_NOTICES.txt') -Force

    Write-Host 'Generating installer artwork...' -ForegroundColor Cyan
    python (Join-Path $PSScriptRoot 'make_art.py')
    if ($LASTEXITCODE -ne 0) { throw 'Installer artwork generation failed.' }

    $iscc = Find-Iscc
    Write-Host "Compiling installer with $iscc" -ForegroundColor Cyan
    & $iscc (Join-Path $PSScriptRoot 'Nightwave.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed.' }

    $output = Join-Path $root 'installer_output\Nightwave-Setup-1.0.0.exe'
    Write-Host ''
    Write-Host "Installer ready: $output" -ForegroundColor Green
}
finally {
    Pop-Location
}
