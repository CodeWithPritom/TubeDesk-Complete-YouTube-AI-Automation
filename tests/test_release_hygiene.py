"""Release hygiene: leak scanner, gitignore, fresh-profile isolation, hardware keys."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "build") not in sys.path:
    sys.path.insert(0, str(ROOT / "build"))

from scan_release import scan_dist  # noqa: E402
from core.system_monitor import get_system_stats, parse_nvidia_smi_csv  # noqa: E402


class ReleaseHygieneTests(unittest.TestCase):
    def test_root_gitignore_keeps_env_example(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env.*", text)
        self.assertIn("!.env.example", text)
        self.assertTrue((ROOT / ".env.example").is_file())

    def test_cloud_gitignore_keeps_env_example(self):
        cloud_dir = ROOT.parent / "tubedesk-cloud"
        if not cloud_dir.is_dir():
            cloud_dir = ROOT / "_vidstudio_cloud"
        cloud_ignore = cloud_dir / ".gitignore"
        if not cloud_ignore.is_file():
            self.skipTest("cloud tree is private and may be absent")
        text = cloud_ignore.read_text(encoding="utf-8")
        self.assertIn(".env.*", text)
        self.assertIn("!.env.example", text)
        self.assertTrue((cloud_dir / ".env.example").is_file())

    def test_scanner_flags_personal_files_and_secret_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "TubeDesk"
            dist.mkdir()
            (dist / ".env.example").write_text("GROQ_API_KEY=\n", encoding="utf-8")
            (dist / "client_secrets.json").write_text("{}", encoding="utf-8")
            (dist / "leak.txt").write_text("token td_live_abcdefghijklmnopqrstuvwxyz\n", encoding="utf-8")
            cookie_dir = dist / "browser_profiles" / "gemini" / "Default"
            cookie_dir.mkdir(parents=True)
            (cookie_dir / "Cookies").write_text("fake", encoding="utf-8")
            findings = scan_dist(dist, ROOT)
            reasons = {item[1] for item in findings}
            names = {item[0] for item in findings}
            self.assertTrue(any("client_secrets.json" in name for name in names))
            self.assertTrue(any("browser_profiles" in name for name in names))
            self.assertTrue(any("secret-looking" in reason or "founder" in reason for reason in reasons))

    def test_root_gitignore_excludes_browser_profiles(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("browser_profiles/", text)

    def test_scanner_allows_clean_example_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "TubeDesk"
            dist.mkdir()
            (dist / ".env.example").write_text("GROQ_API_KEY=\nTUBEDESK_API_KEY=\n# td_live_\n", encoding="utf-8")
            (dist / "README.txt").write_text("Paste a TubeDesk Cloud Key that starts with td_live_\n", encoding="utf-8")
            findings = scan_dist(dist, ROOT)
            self.assertEqual(findings, [])

    def test_nvidia_smi_parser_and_ram_keys(self):
        parsed = parse_nvidia_smi_csv("NVIDIA GeForce RTX 5050, 4100, 8151")
        self.assertTrue(parsed["available"])
        self.assertGreater(parsed["vram_total_gb"], 7.0)
        self.assertEqual(parsed["memory_total_gb"], parsed["vram_total_gb"])
        stats = get_system_stats()
        self.assertIn("ram", stats)
        self.assertGreater(stats["ram"]["total_gb"], 0)
        self.assertGreater(stats["ram_total_gb"], 0)
        self.assertIn("memory_used_gb", stats["gpu"])
        self.assertIn("memory_total_gb", stats["gpu"])
        if not stats["gpu"]["available"]:
            self.assertEqual(stats["gpu"]["vram_total_gb"], 0.0)

    def test_fresh_profile_skips_repo_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env.pop("GROQ_API_KEY", None)
            env.pop("GROQ_FALLBACK_KEY", None)
            env.pop("TUBEDESK_API_KEY", None)
            probe = (
                "import sys\n"
                "from main import apply_fresh_profile\n"
                "apply_fresh_profile(['TubeDesk.exe', '--fresh-profile', sys.argv[1]])\n"
                "from core.app_paths import is_fresh_profile, user_data_root\n"
                "from config import GROQ_API_KEY, USER_DATA_ROOT\n"
                "print(str(user_data_root()))\n"
                "print('1' if is_fresh_profile() else '0')\n"
                "print('SET' if GROQ_API_KEY else 'EMPTY')\n"
                "print(str(USER_DATA_ROOT))\n"
            )
            proc = subprocess.run(
                [sys.executable, "-c", probe, tmp],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(Path(lines[0]).resolve(), Path(tmp).resolve())
            self.assertEqual(lines[1], "1")
            self.assertEqual(lines[2], "EMPTY")
            self.assertEqual(Path(lines[3]).resolve(), Path(tmp).resolve())

    def test_connect_dialog_hides_internal_enums(self):
        from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

        from ui.youtube_connect_dialog import YouTubeConnectDialog

        app = QApplication.instance() or QApplication(sys.argv)
        dialog = YouTubeConnectDialog(add_mode=True)
        dialog.show()
        app.processEvents()
        texts = []
        for widget in dialog.findChildren(QLabel) + dialog.findChildren(QPushButton):
            texts.append(widget.text())
        blob = "\n".join(texts)
        for banned in ("publish_pack", "byo_oauth", "cloud_oauth", "BYO Google OAuth"):
            self.assertNotIn(banned, blob)
        self.assertIn("Work Offline", blob)
        self.assertIn("Connect Your Own Google App", blob)
        self.assertIn("1-Click Connect via TubeDesk Cloud", blob)
        dialog.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
