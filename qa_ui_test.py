import os
import sys
import unittest
from pathlib import Path

# Force headless offscreen platform for automated UI testing
os.environ["QT_QPA_PLATFORM"] = "offscreen"

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QDateTime
from ui.desktop_app import DesktopMainWindow


class DesktopAppUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Create single QApplication instance for tests
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.window = DesktopMainWindow()

    def tearDown(self):
        self.window.close()

    def test_window_initialization(self):
        self.assertIsNotNone(self.window)
        self.assertEqual(self.window.tabs.count(), 3)
        self.assertEqual(self.window.tabs.tabText(0), "📹 Queue & Batch Processing")
        self.assertEqual(self.window.tabs.tabText(1), "✨ SEO Deliverables Inspector")
        self.assertEqual(self.window.tabs.tabText(2), "🚀 YouTube Uploader & Scheduler")

    def test_theme_toggle(self):
        # Initial is light
        self.assertEqual(self.window.current_theme, "light")
        # Toggle to dark
        self.window._toggle_theme()
        self.assertEqual(self.window.current_theme, "dark")
        # Toggle back to light
        self.window._toggle_theme()
        self.assertEqual(self.window.current_theme, "light")

    def test_add_video_queue_and_table_display(self):
        # Simulate adding 2 videos
        v1 = {
            "name": "Market Forces.mp4",
            "path": "E:/Videos/Market Forces.mp4",
            "size_mb": 150.5,
            "selected": True
        }
        v2 = {
            "name": "Consumer Surplus.mp4",
            "path": "E:/Videos/Consumer Surplus.mp4",
            "size_mb": 88.0,
            "selected": True
        }
        self.window.video_queue.extend([v1, v2])
        self.window._refresh_table()

        self.assertEqual(self.window.table.rowCount(), 2)
        self.assertEqual(self.window.table.columnCount(), 8)
        self.assertEqual(self.window.table.item(0, 0).text(), "1")
        self.assertEqual(self.window.table.item(1, 0).text(), "2")
        self.assertEqual(self.window.table.item(0, 3).text(), "Market Forces.mp4")
        self.assertEqual(self.window.table.item(0, 4).text(), "150.5")

        # Test unchecking video 1
        chk0 = self.window.table.cellWidget(0, 1)
        self.assertIsNotNone(chk0)
        self.assertTrue(chk0.isChecked())
        self.window._on_queue_item_toggled(0, False)
        self.assertFalse(self.window.video_queue[0]["selected"])

        # Test Select All / Deselect All
        self.window._select_all_queue(False)
        self.assertFalse(self.window.video_queue[0]["selected"])
        self.assertFalse(self.window.video_queue[1]["selected"])
        self.window._select_all_queue(True)
        self.assertTrue(self.window.video_queue[0]["selected"])
        self.assertTrue(self.window.video_queue[1]["selected"])

        # Test Reordering Queue (Move Down)
        self.window._move_queue_item_down(0)
        self.assertEqual(self.window.video_queue[0]["name"], "Consumer Surplus.mp4")
        self.assertEqual(self.window.video_queue[1]["name"], "Market Forces.mp4")

        # Test Reordering Queue (Move Up)
        self.window._move_queue_item_up(1)
        self.assertEqual(self.window.video_queue[0]["name"], "Market Forces.mp4")
        self.assertEqual(self.window.video_queue[1]["name"], "Consumer Surplus.mp4")

        # Test Removing video 1
        self.window._remove_queue_item(0)
        self.assertEqual(len(self.window.video_queue), 1)
        self.assertEqual(self.window.video_queue[0]["name"], "Consumer Surplus.mp4")
        self.assertEqual(self.window.table.rowCount(), 1)
        self.assertEqual(self.window.table.item(0, 0).text(), "1")

    def test_inspector_population_and_row_clicks(self):
        dummy_result = {
            "video_index": 0,
            "filename": "Market Forces.mp4",
            "final_path": "E:/Videos/Market Forces/Market Forces.mp4",
            "bundle_folder": "E:/Videos/Market Forces",
            "seo": {
                "title": "Demand & Supply Explained: Market Forces in 13 Minutes",
                "description": "📌 SUMMARY:\nComplete lecture overview.",
                "tags": "economics, demand, supply",
                "thumbnail_prompt": "Presenter at blackboard"
            },
            "transcript": {
                "text": "Full transcribed speech content."
            },
            "thumbnail_image": ""
        }
        self.window.processed_results[0] = dummy_result
        self.window._display_video_deliverables(dummy_result)

        self.assertEqual(self.window.insp_title.text(), "Demand & Supply Explained: Market Forces in 13 Minutes")
        self.assertIn("Complete lecture overview", self.window.insp_desc.toPlainText())
        self.assertEqual(self.window.insp_tags.toPlainText(), "economics, demand, supply")
        self.assertEqual(self.window.insp_transcript.toPlainText(), "Full transcribed speech content.")

    def test_youtube_uploader_table_and_scheduling(self):
        bundle_item1 = {
            "video_path": "E:/Videos/Lecture1/Lecture1.mp4",
            "title": "Consumer Surplus Explained",
            "description": "Lecture notes",
            "tags": "microeconomics",
            "privacy": "scheduled",
            "publish_at_iso": "2026-09-02T14:30:00Z",
            "playlist_id": "PL12345",
            "thumbnail_path": ""
        }
        bundle_item2 = {
            "video_path": "E:/Videos/Lecture2/Lecture2.mp4",
            "title": "Producer Surplus Explained",
            "description": "Lecture notes 2",
            "tags": "microeconomics",
            "privacy": "private",
            "thumbnail_path": ""
        }
        self.window.channel_playlists = [
            {"id": "PL12345", "title": "Economics Course", "item_count": 5}
        ]
        self.window.youtube_upload_items.extend([bundle_item1, bundle_item2])
        self.window._refresh_yt_table()

        self.assertEqual(self.window.yt_table.rowCount(), 2)
        self.assertEqual(self.window.yt_table.columnCount(), 10)
        self.assertEqual(self.window.yt_table.item(0, 0).text(), "1")
        self.assertEqual(self.window.yt_table.item(0, 2).text(), "Consumer Surplus Explained")
        
        # Test schedule widget
        dt_widget = self.window.yt_table.cellWidget(0, 4)
        self.assertIsNotNone(dt_widget)
        self.assertTrue(dt_widget.calendarPopup())
        self.assertEqual(dt_widget.displayFormat(), "yyyy-MM-dd hh:mm AP")

        # Test playlist combo widget
        pl_combo = self.window.yt_table.cellWidget(0, 5)
        self.assertIsNotNone(pl_combo)
        self.assertEqual(pl_combo.count(), 2)  # None + 1 playlist
        self.assertEqual(pl_combo.currentData(), "PL12345")

        # Test reordering YouTube upload queue
        self.window._move_yt_item_down(0)
        self.assertEqual(self.window.youtube_upload_items[0]["title"], "Producer Surplus Explained")
        self.assertEqual(self.window.youtube_upload_items[1]["title"], "Consumer Surplus Explained")

        # Test remove item from YouTube queue
        self.window._remove_yt_item(0)
        self.assertEqual(len(self.window.youtube_upload_items), 1)
        self.assertEqual(self.window.youtube_upload_items[0]["title"], "Consumer Surplus Explained")
        self.assertEqual(self.window.yt_table.rowCount(), 1)


if __name__ == "__main__":
    unittest.main()
