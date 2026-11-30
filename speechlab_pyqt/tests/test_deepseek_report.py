import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main  # Apply the application's Qt bootstrap when this test runs alone.

from PyQt5.QtWidgets import QApplication, QLabel
from PyQt5.QtGui import QFont, QFontDatabase
from PyQt5.QtCore import QCoreApplication, QEvent

from pages.rehearsal_chat import PitchReportWidget, RehearsalChatPage, DefenseParagraph
from voice_charts import VoiceMetricChart


@unittest.skipUnless(os.getenv("SPEECHGYM_REPORT_FIXTURE"), "Requires a saved live application report")
class DeepSeekReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))
        cls.app.setFont(QFont("Segoe UI", 10))

    def test_plain_text_coaching_is_visible_in_the_report(self):
        data = json.loads(Path(os.environ['SPEECHGYM_REPORT_FIXTURE']).read_text(encoding='utf-8'))
        text = 'Объясните личный вклад, затем отрепетируйте ответы комиссии.'
        data['defenseAnalysis']['coaching'] = {'rawText': text}
        if isinstance(data.get('modelOutput'), dict):
            data['modelOutput']['coaching'] = {'rawText': text}
        page = RehearsalChatPage()
        try:
            page._clear_inner_layout()
            page._start_processing()
            with patch('pages.rehearsal_chat.show_toast'):
                page._report_loaded(data)
            report = page.findChild(PitchReportWidget)
            self.assertIsNotNone(report)
            report._set_active_tab('preparation')
            self.app.processEvents()
            self.assertIn(text, [label.text() for label in report._active_page.findChildren(QLabel)])
        finally:
            page._reset_all()
            page.close()
            page.deleteLater()
            self.app.processEvents()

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
            self.assertEqual(report._data['voiceAnalysis'], data['voiceAnalysis'])
            if data['voiceAnalysis'].get('available'):
                metrics = [metric for metric in data['voiceAnalysis']['metrics'] if metric.get('available') and metric.get('series')]
                self.assertEqual(len(report.findChildren(VoiceMetricChart)), len(metrics))
            self.assertFalse(page._queue_wait_timer.isActive())
            visible_text = []
            for width in (1280, 800):
                page.resize(width, 900)
                page.show()
                for key, _ in report.TABS:
                    report._set_active_tab(key)
                    self.app.processEvents()
                    self.assertEqual(report._active_tab, key)
                    self.assertTrue(report._active_page.isVisible())
                    visible_text.extend(label.text() for label in report._active_page.findChildren(QLabel))
                    for paragraph in report._active_page.findChildren(DefenseParagraph):
                        self.assertGreaterEqual(paragraph.height(), paragraph.heightForWidth(paragraph.width()))
                    if report._data.get('defenseAnalysis'):
                        self.assertLess(report._report_header.height(), 420)
                    self.assertTrue(page.grab().save(str(path.with_name(f"deepseek_ui_{width}_{key}.png"))))
            def strings(value):
                if isinstance(value, dict):
                    for child in value.values():
                        yield from strings(child)
                elif isinstance(value, list):
                    for child in value:
                        yield from strings(child)
                elif isinstance(value, str) and len(value) >= 30:
                    yield value
            rendered = '\n'.join(visible_text)
            for text in strings(data.get('modelOutput', {})):
                self.assertIn(text, rendered)
        finally:
            page._reset_all()
            page.close()
            page.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
