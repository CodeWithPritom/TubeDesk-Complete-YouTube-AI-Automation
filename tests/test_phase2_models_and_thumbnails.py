"""Phase 2 tests: Ollama client, System Detector, Runtime Registry, 3-Mode Thumbnails, Spec & UI."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "build") not in sys.path:
    sys.path.insert(0, str(ROOT / "build"))

from core.ai_gate import (
    get_ai_status,
    get_image_api_key,
    save_image_api_key,
    save_ollama_selection,
)
from core.channel_dna import optimize_channel_dna_with_ai
from core.log_redact import redact_secrets
from core.ollama_client import (
    chat_json_ollama,
    delete_model,
    hardware_fit_badge,
    is_running,
    list_installed_models,
    list_running_models,
    pull_model,
    unload_model,
    warm_up_model,
)
from core.provider_router import generate_thumbnail_for_mode
from core.runtime_models import (
    list_loaded_whisper_models,
    register_transcriber,
    unload_whisper_model,
)
from core.seo_generator import SEOGenerator
from core.system_detector import detect_system_dependencies
from scan_release import scan_dist


class _MockOllamaHandler(BaseHTTPRequestHandler):
    recorded_requests: list = []

    def log_message(self, format, *args):  # noqa: A002
        return

    def _send_json(self, payload: dict, status: int = 200):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        if self.path == "/api/version":
            return self._send_json({"version": "0.6.5"})
        if self.path == "/api/tags":
            return self._send_json(
                {
                    "models": [
                        {
                            "name": "llama3.1:8b",
                            "size": int(4.9 * (1024 ** 3)),
                            "details": {"parameter_size": "8B"},
                        },
                        {
                            "name": "qwen2.5:7b",
                            "size": int(4.7 * (1024 ** 3)),
                            "details": {"parameter_size": "7B"},
                        },
                    ]
                }
            )
        if self.path == "/api/ps":
            return self._send_json(
                {
                    "models": [
                        {
                            "name": "llama3.1:8b",
                            "size": int(5.1 * (1024 ** 3)),
                            "size_vram": int(4.8 * (1024 ** 3)),
                        }
                    ]
                }
            )
        return self._send_json({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        self.__class__.recorded_requests.append((self.path, body))

        if self.path == "/api/generate":
            return self._send_json({"done": True, "keep_alive": body.get("keep_alive")})
        if self.path == "/api/chat":
            return self._send_json(
                {
                    "message": {
                        "role": "assistant",
                        "content": '```json\n{"title":"Local Viral Title","summary":"Hook","description":"Desc","tags":"tag1, tag2","thumbnail_prompt":"studio shot","positioning":"Fast creator tech","target_audience":"Beginners","keyword_pillars":["ai","video"],"hook_style":"Bold question","description_template":"Subscribe!"}\n```',
                    }
                }
            )
        if self.path == "/api/pull":
            lines = [
                json.dumps({"status": "pulling manifest"}),
                json.dumps({"status": "downloading", "completed": 50, "total": 100}),
                json.dumps({"status": "downloading", "completed": 100, "total": 100}),
                json.dumps({"status": "success"}),
            ]
            payload = ("\n".join(lines) + "\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        return self._send_json({"error": "not found"}, 404)

    def do_DELETE(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        self.__class__.recorded_requests.append(("DELETE:" + self.path, body))
        return self._send_json({"status": "ok"})


class OllamaClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _MockOllamaHandler)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _MockOllamaHandler.recorded_requests.clear()

    def test_loopback_validation_rejects_remote_hosts(self):
        with self.assertRaises(ValueError):
            is_running("https://evil.example.com:11434")
        with self.assertRaises(ValueError):
            chat_json_ollama("llama3.1:8b", "sys", "usr", base_url="http://192.168.1.50:11434")

    def test_version_tags_ps_warm_unload_delete_and_pull(self):
        ok, ver = is_running(self.base_url)
        self.assertTrue(ok)
        self.assertEqual(ver, "0.6.5")

        installed = list_installed_models(self.base_url)
        self.assertEqual([m["name"] for m in installed], ["llama3.1:8b", "qwen2.5:7b"])

        live = list_running_models(self.base_url)
        self.assertEqual(live[0]["name"], "llama3.1:8b")
        self.assertGreater(live[0]["vram_gb"], 4.0)

        self.assertTrue(warm_up_model("llama3.1:8b", base_url=self.base_url)[0])
        self.assertTrue(unload_model("llama3.1:8b", base_url=self.base_url)[0])
        gen_reqs = [b for p, b in _MockOllamaHandler.recorded_requests if p == "/api/generate"]
        self.assertEqual(gen_reqs[0]["keep_alive"], "10m")
        self.assertEqual(gen_reqs[1]["keep_alive"], 0)

        progress_events = []
        pull_ok, _ = pull_model(
            "llama3.1:8b",
            base_url=self.base_url,
            progress_cb=lambda pct, txt: progress_events.append((pct, txt)),
        )
        self.assertTrue(pull_ok)
        self.assertTrue(any(p == 100 for p, _ in progress_events))

        # Cancellation aborts early
        cancel_ok, cancel_msg = pull_model(
            "llama3.1:8b",
            base_url=self.base_url,
            check_cancel=lambda: True,
        )
        self.assertFalse(cancel_ok)
        self.assertIn("cancelled", cancel_msg.lower())

        self.assertTrue(delete_model("qwen2.5:7b", base_url=self.base_url)[0])

    def test_chat_json_recovers_fenced_json_and_seo_dna_work_without_keys(self):
        parsed = chat_json_ollama("llama3.1:8b", "sys", "usr", base_url=self.base_url)
        self.assertEqual(parsed["title"], "Local Viral Title")

        with patch("core.ollama_client.OLLAMA_BASE_URL", self.base_url), patch(
            "core.seo_generator.SEOGenerator.generate_seo", wraps=SEOGenerator(provider="ollama", default_model="llama3.1:8b").generate_seo
        ):
            gen = SEOGenerator(provider="ollama", default_model="llama3.1:8b")
            with patch("core.ollama_client.chat_json_ollama", side_effect=lambda m, s, u, **kw: chat_json_ollama(m, s, u, base_url=self.base_url)):
                seo = gen.generate_seo("clip.mp4", "[00:00] Hello world")
            self.assertEqual(seo["title"], "Local Viral Title")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_ollama_selection("llama3.1:8b", root=root)
            with patch("core.ollama_client.is_running", return_value=(True, "0.6.5")):
                st = get_ai_status(root=root)
                self.assertTrue(st["ready"])
                self.assertEqual(st["pill_text"], "AI: Ready (Local)")
            with patch("core.ollama_client.is_running", return_value=(False, "")):
                st2 = get_ai_status(root=root)
                self.assertFalse(st2["ready"])
                self.assertEqual(st2["pill_text"], "AI: Ollama Stopped")
            with patch("core.ollama_client.chat_json_ollama", return_value=parsed):
                opt = optimize_channel_dna_with_ai(
                    {"channel_name": "Demo", "niche": "Tech"}, root=root
                )
            self.assertEqual(opt["positioning"], "Fast creator tech")

    def test_hardware_fit_badge(self):
        self.assertEqual(hardware_fit_badge(4.9, 8.0, 16.0), "Fits GPU")
        self.assertEqual(hardware_fit_badge(9.0, 8.0, 16.0), "GPU + RAM Split")
        self.assertEqual(hardware_fit_badge(8.0, 0.0, 16.0), "CPU Mode (Slower)")


class SystemDetectorAndRuntimeTests(unittest.TestCase):
    def test_detect_system_dependencies_shape(self):
        with patch("core.system_detector.ollama_is_running", return_value=(False, "")), patch(
            "core.system_detector._probe_loopback", return_value=False
        ):
            deps = detect_system_dependencies(include_hardware=False)
        for key in ("ffmpeg", "gpu", "ollama", "browser", "local_image"):
            self.assertIn(key, deps)
            self.assertIn("status", deps[key])

    def test_runtime_whisper_registry_unloads_cleanly(self):
        fake = MagicMock()
        fake.model = object()
        fake.model_size = "medium"
        fake.device = "cuda"
        fake.compute_type = "float16"

        def _unload():
            fake.model = None

        fake.unload.side_effect = _unload
        register_transcriber(fake)
        loaded = list_loaded_whisper_models()
        self.assertTrue(any(m["name"] == "medium" for m in loaded))
        count = unload_whisper_model("medium")
        self.assertGreaterEqual(count, 1)
        fake.unload.assert_called_once()
        self.assertFalse(any(m["name"] == "medium" for m in list_loaded_whisper_models()))


class ThumbnailRoutingAndSecurityTests(unittest.TestCase):
    def test_fal_key_redaction_leak_guard_and_dpapi_vault(self):
        fal_tok = "fal_" + "AbCdEfGhIjKlMnOpQrSt1234"
        fal_pair = "Key 12345678-1234-1234-1234-1234567890ab:0123456789abcdef0123456789abcdef"
        red = redact_secrets(f"tok={fal_tok} auth={fal_pair}")
        self.assertNotIn(fal_tok, red)
        self.assertNotIn("0123456789abcdef0123456789abcdef", red)

        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "TubeDesk"
            dist.mkdir()
            (dist / "leak.txt").write_text(fal_tok, encoding="utf-8")
            findings = scan_dist(dist, ROOT)
            self.assertTrue(any(f[0] == "leak.txt" for f in findings))

            save_image_api_key("fal", fal_tok, root=Path(tmp))
            self.assertEqual(get_image_api_key("fal", root=Path(tmp)), fal_tok)

    def test_provider_router_3_modes(self):
        with (
            patch("core.browser_session.get_session_status", return_value={"signed_in": True}),
            patch("core.provider_router.generate_ai_thumbnail", return_value=(True, "b.jpg")) as m_b,
        ):
            ok, path = generate_thumbnail_for_mode(
                mode="local_byok",
                seo_title="T",
                thumbnail_prompt="P",
                output_path="out.jpg",
                thumbnail_mode="browser",
                headless=False,
            )
            self.assertTrue(ok)
            self.assertEqual(path, "b.jpg")
            self.assertFalse(m_b.call_args.kwargs["headless"])

        with patch("core.provider_router.generate_fast_api_thumbnail", return_value=(True, "a.jpg")) as m_a:
            ok, path = generate_thumbnail_for_mode(
                mode="local_byok",
                seo_title="T",
                thumbnail_prompt="P",
                output_path="out.jpg",
                thumbnail_mode="api",
                thumbnail_api_provider="fal",
            )
            self.assertTrue(ok)
            self.assertEqual(path, "a.jpg")
            self.assertEqual(m_a.call_args.kwargs["provider"], "fal")

        with patch("core.provider_router.generate_local_image_thumbnail", return_value=(True, "l.jpg")) as m_l:
            ok, path = generate_thumbnail_for_mode(
                mode="local_byok",
                seo_title="T",
                thumbnail_prompt="P",
                output_path="out.jpg",
                thumbnail_mode="local",
                thumbnail_local_backend="sd_forge",
            )
            self.assertTrue(ok)
            self.assertEqual(path, "l.jpg")
            self.assertEqual(m_l.call_args.kwargs["backend"], "sd_forge")


class Phase2UISmokeAndSpecTests(unittest.TestCase):
    def test_tubedesk_spec_option_a_playwright_driver_enabled(self):
        spec_text = (ROOT / "build" / "tubedesk.spec").read_text(encoding="utf-8")
        self.assertIn('collect_data_files("playwright")', spec_text)
        self.assertIn('"ms-playwright"', spec_text)
        self.assertNotIn('    "playwright",', spec_text.split("excludes = [", 1)[1].split("]", 1)[0])

    def test_models_tab_and_3_mode_thumbnail_card(self):
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import DesktopMainWindow

        app = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        win.show()
        app.processEvents()
        try:
            self.assertEqual(len(win.nav_buttons), 6)
            self.assertIn("models", win.nav_buttons)
            self.assertTrue(hasattr(win, "models_hub"))
            self.assertTrue(hasattr(win, "model_manager"))
            self.assertEqual(win.model_manager.table.columnCount(), 5)
            self.assertTrue(hasattr(win, "thumbnail_engine_card"))
            self.assertTrue(win.chk_show_browser.isChecked())
        finally:
            win.close()
            app.processEvents()
            win.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
