"""Create a Desktop shortcut that launches TubeDesk with pythonw.exe (no CMD)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from core.win_process import windows_no_window_kwargs


def create_desktop_shortcut() -> bool:
    project_dir = Path(__file__).resolve().parent
    pythonw = project_dir / "venv" / "Scripts" / "pythonw.exe"
    start_bat = project_dir / "START.bat"
    main_py = project_dir / "main.py"
    icon = project_dir / "assets" / "tubedesk.ico"

    if pythonw.exists() and main_py.exists():
        target = pythonw
        arguments = f'"{main_py}"'
    elif start_bat.exists():
        target = start_bat
        arguments = ""
    else:
        print(f"[ERROR] Neither pythonw.exe nor START.bat found in {project_dir}")
        return False

    desktop_dir = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
    if not desktop_dir.exists():
        one = Path(os.environ.get("USERPROFILE", "")) / "OneDrive" / "Desktop"
        desktop_dir = one if one.exists() else desktop_dir

    desktop_dir.mkdir(parents=True, exist_ok=True)
    shortcut_path = desktop_dir / "TubeDesk.lnk"

    def q(p: Path) -> str:
        return str(p).replace("'", "''")

    icon_line = f"$Shortcut.IconLocation = '{q(icon)}'" if icon.exists() else ""
    args_line = f"$Shortcut.Arguments = '{arguments.replace(chr(39), chr(39)+chr(39))}'" if arguments else ""

    ps = f"""
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut('{q(shortcut_path)}')
$Shortcut.TargetPath = '{q(target)}'
$Shortcut.WorkingDirectory = '{q(project_dir)}'
$Shortcut.Description = 'TubeDesk - YouTube Automation'
$Shortcut.WindowStyle = 1
{args_line}
{icon_line}
$Shortcut.Save()
Write-Output 'OK'
"""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
            check=True,
            capture_output=True,
            text=True,
            **windows_no_window_kwargs(),
        )
        print(f"[OK] Desktop shortcut created: {shortcut_path}")
        print("     Double-click 'TubeDesk' on your Desktop to open the app.")
        return True
    except Exception as e:
        print(f"[WARN] Could not create desktop shortcut: {e}")
        print(f"       You can still open the app with: {start_bat}")
        return False


if __name__ == "__main__":
    # Allow running before package imports if launched as a script from SETUP.bat
    root = Path(__file__).resolve().parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    ok = create_desktop_shortcut()
    sys.exit(0 if ok else 1)
