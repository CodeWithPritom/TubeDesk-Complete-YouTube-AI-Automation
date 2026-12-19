# Creates Desktop\TubeDesk.lnk -> venv\Scripts\pythonw.exe main.py (no CMD)
$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = Join-Path $projectDir "venv\Scripts\pythonw.exe"
$mainPy = Join-Path $projectDir "main.py"
$startBat = Join-Path $projectDir "START.bat"
$icon = Join-Path $projectDir "assets\tubedesk.ico"

$desktopPath = Join-Path $env:USERPROFILE "Desktop"
if (-not (Test-Path $desktopPath)) {
    $oneDrive = Join-Path $env:USERPROFILE "OneDrive\Desktop"
    if (Test-Path $oneDrive) { $desktopPath = $oneDrive }
}

$shortcutPath = Join-Path $desktopPath "TubeDesk.lnk"
$wsh = New-Object -ComObject WScript.Shell
$shortcut = $wsh.CreateShortcut($shortcutPath)
if ((Test-Path $pythonw) -and (Test-Path $mainPy)) {
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = "`"$mainPy`""
} else {
    $shortcut.TargetPath = $startBat
}
$shortcut.WorkingDirectory = $projectDir
$shortcut.Description = "TubeDesk - YouTube Automation"
if (Test-Path $icon) { $shortcut.IconLocation = $icon }
$shortcut.Save()

Write-Host "SUCCESS: Shortcut created at: $shortcutPath"
