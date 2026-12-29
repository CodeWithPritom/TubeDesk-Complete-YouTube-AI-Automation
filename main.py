import os
import sys
import traceback
import warnings
import subprocess
from pathlib import Path

# Suppress non-critical library deprecation warnings in console output
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)

# Add bundle/repo root to sys.path (PyInstaller sets _MEIPASS when frozen)
if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
    ROOT_DIR = Path(sys._MEIPASS)
else:
    ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

_FOUNDER_ENV_KEYS = (
    "GROQ_API_KEY",
    "GROQ_FALLBACK_KEY",
    "TUBEDESK_API_KEY",
    "VIDSTUDIO_API_KEY",
    "YOUTUBE_CLIENT_SECRETS",
    "YOUTUBE_DESCRIPTION_FOOTER",
    "YOUTUBE_INTRO_PATH",
)


def apply_fresh_profile(argv=None) -> None:
    """Point user data at a clean directory before config/app_paths are imported."""
    args = list(sys.argv if argv is None else argv)
    if "--fresh-profile" not in args:
        return
    idx = args.index("--fresh-profile")
    if idx + 1 >= len(args) or str(args[idx + 1]).startswith("-"):
        raise SystemExit("Usage: TubeDesk.exe --fresh-profile <dir>")
    dest = Path(args[idx + 1]).expanduser().resolve()
    dest.mkdir(parents=True, exist_ok=True)
    os.environ["TUBEDESK_USER_DATA_ROOT"] = str(dest)
    os.environ["TUBEDESK_FRESH_PROFILE"] = "1"
    for key in _FOUNDER_ENV_KEYS:
        os.environ.pop(key, None)


def _show_fatal(title: str, message: str) -> None:
    """Best-effort GUI error so Launch does not silently vanish."""
    try:
        print(f"\n[FATAL] {title}\n{message}\n")
    except Exception:
        pass
    try:
        from PyQt6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, title, message)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
        except Exception:
            pass


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "TubeDesk.YouTubeAutomation.Desktop"
        )
    except Exception:
        pass


def cli_mode(argv=None) -> str:
    args = list(sys.argv if argv is None else argv)
    if "--portal-server" in args:
        return "portal"
    if "--self-check" in args:
        return "self-check"
    return "gui"


def run_portal_server() -> int:
    """Frozen-safe Insights portal. No QApplication, no TTY log config."""
    from core.app_logging import setup_app_logging, get_logger
    from core.app_paths import ensure_user_data_dirs

    setup_app_logging()
    ensure_user_data_dirs()
    log = get_logger()
    try:
        import uvicorn
        from portal.server import app as portal_app

        raw_port = os.environ.get("TUBEDESK_PORTAL_PORT", "8000").strip()
        try:
            port = int(raw_port)
            if not (1024 <= port <= 65535):
                port = 8000
        except ValueError:
            port = 8000

        log.info("Starting Insights portal on 127.0.0.1:%d", port)
        uvicorn.run(
            portal_app,
            host="127.0.0.1",
            port=port,
            log_config=None,
            access_log=False,
        )
        return 0
    except Exception:
        log.exception("Portal server failed")
        return 1


def run_self_check() -> int:
    """Comprehensive packaging verification: assets, all app modules, and offscreen GUI boot."""
    import importlib

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["TUBEDESK_SKIP_WIZARD"] = "1"

    from core.app_logging import setup_app_logging, get_logger
    from core.app_paths import bundle_root, ensure_user_data_dirs, user_data_root

    setup_app_logging()
    ensure_user_data_dirs()
    log = get_logger()
    errors = []

    bundle = bundle_root()
    user = user_data_root()
    if not bundle.exists():
        errors.append(f"BUNDLE_ROOT missing: {bundle}")
    if not user.exists():
        errors.append(f"USER_DATA_ROOT missing: {user}")

    required = [
        bundle / "assets" / "tubedesk.ico",
        bundle / "portal" / "templates" / "index.html",
        bundle / "portal" / "static" / "css" / "portal.css",
    ]
    for path in required:
        if not path.is_file():
            errors.append(f"Missing bundled asset: {path}")

    try:
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        if not ffmpeg or not os.path.exists(ffmpeg):
            errors.append("imageio_ffmpeg binary is not available")
    except Exception as e:
        errors.append(f"imageio_ffmpeg import failed: {e}")

    required_modules = (
        "core.ai_gate",
        "core.app_logging",
        "core.app_paths",
        "core.browser_session",
        "core.bundle_loader",
        "core.channel_analyzer",
        "core.channel_dna",
        "core.channel_memory",
        "core.channel_workspace",
        "core.chapter_validator",
        "core.cloud_browser_auth",
        "core.cloud_client",
        "core.context_guard",
        "core.diagnostics",
        "core.audio_analyzer",
        "core.file_manager",
        "core.hardware_profiler",
        "core.image_generator",
        "core.job_checkpoint",
        "core.language_support",
        "core.log_redact",
        "core.long_video_pipeline",
        "core.model_manager",
        "core.ollama_client",
        "core.path_guard",
        "core.provider_router",
        "core.publish_pack",
        "core.runtime_models",
        "core.secret_store",
        "core.seo_generator",
        "core.shorts_cutter",
        "core.subtitle_exporter",
        "core.system_detector",
        "core.system_monitor",
        "core.telemetry",
        "core.transcriber",
        "core.updater",
        "core.user_settings",
        "core.video_editor",
        "core.win_process",
        "core.youtube_oauth",
        "core.youtube_uploader",
        "ui.account_plan_card",
        "ui.ai_connect_dialog",
        "ui.channel_dna_widget",
        "ui.cloud_dialogs",
        "ui.cloud_skills_widget",
        "ui.confirm_upload_dialog",
        "ui.ctr_preview_dialog",
        "ui.desktop_app",
        "ui.feedback_dialog",
        "ui.help_guide",
        "ui.hw_scan",
        "ui.icons",
        "ui.model_manager_widget",
        "ui.models_hub_view",
        "ui.queue_empty_state",
        "ui.setup_wizard",
        "ui.shell",
        "ui.shorts_cutter_widget",
        "ui.splash",
        "ui.audio_intelligence_panel",
        "ui.theme",
        "ui.thumbnail_engine_card",
        "ui.update_dialog",
        "ui.views",
        "ui.youtube_connect_dialog",
        "portal.server",
        "portal.youtube_analytics",
        "portal.ai_strategist",
    )
    for mod_name in required_modules:
        try:
            importlib.import_module(mod_name)
        except Exception as e:
            errors.append(f"Module import failed ({mod_name}): {e}")

    # Verify PEP 562 lazy exports on core/__init__.py resolve cleanly
    try:
        import core

        optional_playwright = {
            "ChatGPTThumbnailGenerator",
            "generate_chatgpt_thumbnail",
            "GeminiThumbnailGenerator",
            "generate_gemini_thumbnail",
        }
        for export_name in getattr(core, "__all__", ()):
            if export_name in optional_playwright:
                continue
            getattr(core, export_name)
    except Exception as e:
        errors.append(f"core lazy export resolution failed: {e}")

    # Verify QtSvg vector icon rendering works inside this runtime/frozen bundle
    try:
        from PyQt6.QtSvg import QSvgRenderer  # noqa: F401
        from PyQt6.QtWidgets import QApplication
        from ui.icons import svg_pixmap

        _app_svg = QApplication.instance() or QApplication(["TubeDesk", "--self-check"])
        _pm = svg_pixmap("queue", "#f5f5f5", 20)
        if _pm.isNull():
            errors.append("SVG icon rendering returned a null QPixmap")
    except Exception as e:
        errors.append(f"QtSvg icon self-check failed: {e}")

    # Verify Option A lightweight Playwright driver is importable inside frozen builds
    try:
        import playwright.sync_api  # noqa: F401
    except Exception as e:
        errors.append(f"playwright driver import failed: {e}")

    # Verify full offscreen GUI startup (catches frozen-only missing imports & Qt issues)
    gui_boot_status = "SKIPPED"
    if not errors:
        win = None
        app = None
        try:
            from PyQt6.QtWidgets import QApplication
            from ui.desktop_app import DesktopMainWindow

            app = QApplication.instance() or QApplication(["TubeDesk", "--self-check"])
            win = DesktopMainWindow()
            win.show()
            app.processEvents()
            title = win.windowTitle()
            if not title.startswith("TubeDesk"):
                errors.append(f"Unexpected window title: {title!r}")
            else:
                gui_boot_status = "OK"
        except Exception as e:
            errors.append(f"Offscreen GUI boot failed: {e}")
        finally:
            if win is not None:
                try:
                    timer = getattr(win, "monitor_timer", None)
                    if timer is not None:
                        timer.stop()
                    win.close()
                    if app is not None:
                        app.processEvents()
                    mm = getattr(win, "model_manager", None)
                    scan = getattr(mm, "_scan", None) if mm is not None else None
                    if scan is not None and scan.isRunning():
                        scan.wait(3000)
                    stats = getattr(win, "_stats_worker", None)
                    if stats is not None and stats.isRunning():
                        stats.wait(3000)
                    win.deleteLater()
                    if app is not None:
                        app.processEvents()
                except Exception:
                    pass

    if errors:
        for err in errors:
            log.error("self-check: %s", err)
            print(f"SELF-CHECK FAIL: {err}")
        return 1

    log.info("self-check ok bundle=%s user=%s gui_boot=%s", bundle, user, gui_boot_status)
    try:
        from core.app_paths import user_data_path

        marker = user_data_path("logs", "self_check.txt")
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            f"SELF-CHECK OK\nBUNDLE_ROOT={bundle}\nUSER_DATA_ROOT={user}\nGUI_BOOT={gui_boot_status}\n",
            encoding="utf-8",
        )
    except Exception:
        log.exception("self-check marker write failed")
    print("SELF-CHECK OK")
    print(f"BUNDLE_ROOT={bundle}")
    print(f"USER_DATA_ROOT={user}")
    print(f"GUI_BOOT={gui_boot_status}")
    return 0


def check_environment():
    """Runs a quick pre-flight check for GPU, CUDA, and dependencies."""
    from core.transcriber import setup_cuda_dlls
    from core.system_monitor import get_system_stats
    from core.app_paths import bundle_root, user_data_root

    print("=" * 65)
    print("  TubeDesk — YouTube Automation (Desktop)")
    print("=" * 65)
    print(f"• Python Version : {sys.version.split()[0]} ({sys.platform})")
    print(f"• Bundle Root    : {bundle_root()}")
    print(f"• User Data Root : {user_data_root()}")

    setup_cuda_dlls()

    stats = get_system_stats()
    gpu = stats["gpu"]

    if gpu["available"]:
        print(f"• GPU Status     : CUDA Active -> {gpu['name']}")
    else:
        print("• GPU Status     : CPU Mode (No CUDA acceleration)")

    print(f"• System RAM     : {stats['ram_used_gb']} / {stats['ram_total_gb']} GB used")

    try:
        import faster_whisper
        print(f"• faster-whisper : Installed (v{faster_whisper.__version__})")
    except ImportError:
        print("• faster-whisper : Missing — reinstall TubeDesk or run SETUP.bat")

    try:
        import groq  # noqa: F401
        print("• Groq SDK       : Installed")
    except ImportError:
        print("• Groq SDK       : Missing — reinstall TubeDesk or run SETUP.bat")

    print("=" * 65)


def launch_app():
    """Launches the PyQt6 Desktop Window application."""
    from core.app_logging import setup_app_logging, get_logger
    from core.app_paths import ensure_user_data_dirs, is_frozen

    setup_app_logging()
    ensure_user_data_dirs()
    log = get_logger()
    _set_windows_app_id()

    app = None
    splash = None
    try:
        from PyQt6.QtGui import QIcon
        from PyQt6.QtWidgets import QApplication
        from ui.splash import SplashScreen
        from config import APP_ICON_FILE

        app = QApplication.instance() or QApplication(sys.argv)
        if APP_ICON_FILE.exists():
            app.setWindowIcon(QIcon(str(APP_ICON_FILE)))
        splash = SplashScreen()
        splash.show()
        splash.set_status("Checking environment…")
    except Exception as e:
        log.error("Splash failed: %s", e)

    try:
        check_environment()
    except Exception as e:
        traceback.print_exc()
        log.exception("Environment check failed")
        if splash is not None:
            splash.finish()
        _show_fatal(
            "TubeDesk — Environment check failed",
            f"{e}\n\nSee logs for details, then launch TubeDesk again.",
        )
        return

    try:
        if splash is not None:
            splash.set_status("Opening workspace…")
        from ui.desktop_app import launch_pyqt
        log.info("Opening TubeDesk desktop window")
        launch_pyqt(app=app, splash=splash)
    except ImportError as e:
        if splash is not None:
            splash.finish()
        if "PyQt6" in str(e) and not is_frozen():
            log.warning("PyQt6 missing; falling back to Streamlit")
            app_path = ROOT_DIR / "ui" / "app.py"
            from core.win_process import console_python, windows_no_window_kwargs
            cmd = [
                console_python(),
                "-m",
                "streamlit",
                "run",
                str(app_path),
                "--server.address",
                "127.0.0.1",
            ]
            try:
                subprocess.run(cmd, **windows_no_window_kwargs())
            except KeyboardInterrupt:
                print("\nApp stopped by user.")
        else:
            traceback.print_exc()
            log.exception("Launch failed")
            _show_fatal(
                "TubeDesk — Launch failed",
                f"{e}\n\nSee logs for details, then launch TubeDesk again.",
            )
    except Exception as e:
        traceback.print_exc()
        log.exception("Unexpected launch error")
        if splash is not None:
            splash.finish()
        _show_fatal(
            "TubeDesk — Unexpected error",
            f"{e}\n\nIf this keeps happening, check logs/tubedesk.log",
        )


def main(argv=None) -> int:
    apply_fresh_profile(argv)
    mode = cli_mode(argv)
    if mode == "portal":
        return run_portal_server()
    if mode == "self-check":
        return run_self_check()
    launch_app()
    return 0


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    apply_fresh_profile()
    raise SystemExit(main())
