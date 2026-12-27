# Build TubeDesk onedir exe and, if Inno Setup is installed, TubeDesk-Setup-x64.exe
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root "venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "venv python not found at $Python. Run 'python -m venv venv' and 'pip install -r requirements.txt' first."
}

Write-Host "==> Reading APP_VERSION from config.py"
$Version = & $Python -c "from config import APP_VERSION; print(APP_VERSION)"
if (-not $Version) { throw "Could not read APP_VERSION from config.py" }
$Version = $Version.Trim()
Write-Host "    APP_VERSION=$Version"

Write-Host "==> Ensuring PyInstaller is installed in venv"
& $Python -m pip install "pyinstaller>=6.3.0"
if ($LASTEXITCODE -ne 0) { throw "Failed to install PyInstaller" }

$Work = Join-Path $Root "build_temp"
$Dist = Join-Path $Root "dist"
if (Test-Path $Work) { Remove-Item -Recurse -Force $Work }

Write-Host "==> Building dist\TubeDesk\TubeDesk.exe"
& $Python -m PyInstaller --noconfirm --clean --workpath $Work --distpath $Dist (Join-Path $Root "build\tubedesk.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$Exe = Join-Path $Dist "TubeDesk\TubeDesk.exe"
if (-not (Test-Path $Exe)) { throw "Expected $Exe was not produced" }

Write-Host "==> Leak Guard scan of dist\TubeDesk"
& $Python (Join-Path $Root "build\scan_release.py") --dist (Join-Path $Dist "TubeDesk") --repo $Root
if ($LASTEXITCODE -ne 0) { throw "Leak Guard failed. dist\TubeDesk contains personal files or founder secrets." }
Write-Host "    leak guard OK"

Write-Host "==> Running TubeDesk.exe --self-check"
$Check = Start-Process -FilePath $Exe -ArgumentList "--self-check" -Wait -PassThru -NoNewWindow
if ($Check.ExitCode -ne 0) {
    throw "TubeDesk.exe --self-check failed with exit code $($Check.ExitCode). See %LOCALAPPDATA%\TubeDesk\logs or repo logs."
}
Write-Host "    self-check OK"

Write-Host "==> Verifying --fresh-profile isolation"
$Fresh = Join-Path $env:TEMP ("TubeDeskFresh_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Fresh | Out-Null
$FreshCheck = Start-Process -FilePath $Exe -ArgumentList @("--fresh-profile", $Fresh, "--self-check") -Wait -PassThru -NoNewWindow
if ($FreshCheck.ExitCode -ne 0) {
    throw "TubeDesk.exe --fresh-profile --self-check failed with exit code $($FreshCheck.ExitCode)"
}
$Marker = Join-Path $Fresh "logs\self_check.txt"
if (-not (Test-Path $Marker)) {
    throw "Fresh-profile self-check did not write $Marker"
}
$MarkerText = Get-Content -Raw $Marker
if ($MarkerText -notmatch [regex]::Escape($Fresh)) {
    throw "Fresh-profile USER_DATA_ROOT did not point at $Fresh"
}
$RepoEnv = Join-Path $Root ".env"
$FreshEnv = Join-Path $Fresh ".env"
if ((Test-Path $RepoEnv) -and (Test-Path $FreshEnv)) {
    $RepoGroq = (Select-String -Path $RepoEnv -Pattern "^GROQ_API_KEY=(.+)$" | Select-Object -First 1)
    if ($RepoGroq -and $RepoGroq.Matches[0].Groups[1].Value.Trim()) {
        $Secret = $RepoGroq.Matches[0].Groups[1].Value.Trim()
        $FreshText = Get-Content -Raw $FreshEnv
        if ($FreshText -and $FreshText.Contains($Secret)) {
            throw "Fresh-profile .env inherited a founder key from the repo"
        }
    }
}
Write-Host "    fresh-profile OK ($Fresh)"

function Find-ISCC {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    foreach ($path in $candidates) {
        if ($path -and (Test-Path $path)) { return $path }
    }
    return $null
}

$Iscc = Find-ISCC
if (-not $Iscc) {
    Write-Host "==> Inno Setup (ISCC.exe) not found. Onedir build is ready:"
    Write-Host "    $Exe"
    Write-Host "    Install Inno Setup 6, then re-run this script to produce dist\installer\TubeDesk-Setup-x64.exe"
    exit 0
}

Write-Host "==> Compiling installer with $Iscc"
$Iss = Join-Path $Root "build\tubedesk_installer.iss"
& $Iscc "/DMyAppVersion=$Version" $Iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed" }

$Setup = Join-Path $Dist "installer\TubeDesk-Setup-x64.exe"
if (-not (Test-Path $Setup)) { throw "Expected $Setup was not produced" }
Write-Host "==> Installer ready: $Setup"
