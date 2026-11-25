import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QFont, QFontDatabase
from PyQt5.QtCore import QCoreApplication, QEvent

from pages.rehearsal_chat import PitchReportWidget, RehearsalChatPage


@unittest.skipUnless(os.getenv("SPEECHGYM_REPORT_FIXTURE"), "Requires a saved live application report")
class DeepSeekReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))
        cls.app.setFont(QFont("Segoe UI", 10))

    def test_application_report_opens_all_tabs_with_voice_model_offline(self):
        path = Path(os.environ["SPEECHGYM_REPORT_FIXTURE"])
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["analysisMeta"]["model"], "deepseek-flash")
        page = RehearsalChatPage()
        try:
            page._clear_inner_layout()
            page._start_processing()
            with patch("pages.rehearsal_chat.show_toast"):
                page._report_loaded(data)
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            report = page.findChild(PitchReportWidget)
            self.assertIsNotNone(report)
            self.assertEqual(report._data["nextVersion"]["fullText"], data["nextVersion"]["fullText"])
            self.assertEqual(len(report._data["recommendations"]), len(data["recommendationDetails"]))
            self.assertEqual(page._report_id, data["reportId"])
            self.assertFalse(page._queue_wait_timer.isActive())
            for width in (1280, 800):
                page.resize(width, 900)
                page.show()
                for key, _ in report.TABS:
                    report._set_active_tab(key)
                    self.app.processEvents()
                    self.assertEqual(report._active_tab, key)
                    self.assertTrue(report._active_page.isVisible())
                    self.assertTrue(page.grab().save(str(path.with_name(f"deepseek_ui_{width}_{key}.png"))))
        finally:
            page._reset_all()
            page.close()
            page.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
