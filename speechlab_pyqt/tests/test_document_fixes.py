import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import main  # Configure Qt exactly as the desktop entry point does.

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QFont, QFontDatabase
from PyQt5.QtWidgets import QApplication, QLabel

from pages.rehearsal_chat import PitchReportWidget, RehearsalChatPage
from pages.settings_page import SettingsPage
from widgets import AvatarLabel


class DocumentFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'segoeui.ttf'
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
            cls.app.setFont(QFont('Segoe UI', 10))

    def test_profile_photo_selection_renders_without_crashing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'аватар.png')
            image = QImage(120, 60, QImage.Format_RGB32)
            image.fill(Qt.red)
            self.assertTrue(image.save(path))
            page = SettingsPage()
            try:
                with patch('pages.settings_page.QFileDialog.getOpenFileName', return_value=(path, '')):
                    page._choose_photo()
                self.assertEqual(page._avatar_url, path)
                rendered = page.avatar.grab().toImage()
                color = rendered.pixelColor(rendered.width() // 2, rendered.height() // 2)
                self.assertGreater(color.red(), 240)
                self.assertLess(color.green(), 20)
                page.avatar.set_image('')
                self.assertFalse(page.avatar.grab().isNull())
            finally:
                page.close()
                page.deleteLater()

    def test_header_hides_duplicate_but_keeps_distinct_goal(self):
        page = RehearsalChatPage()
        try:
            page._apply_session_header({'title': 'НИР', 'goal': ' нир '})
            self.assertEqual(page.header_title.text(), 'НИР')
            self.assertTrue(page.header_sub.isHidden())
            page._apply_session_header({'title': 'НИР', 'goal': 'Промежуточная защита'})
            self.assertEqual(page.header_sub.text(), 'Промежуточная защита')
            self.assertFalse(page.header_sub.isHidden())
        finally:
            page.close()
            page.deleteLater()

    def test_terminology_survives_api_mapping_and_opens_in_report(self):
        page = RehearsalChatPage()
        report = None
        try:
            terminology = {'available': True, 'items': [{
                'term': 'Корреляция', 'status': 'needs_review',
                'quote': 'Корреляция доказывает причинную связь.',
                'explanation': 'Нужна проверка определения.',
            }]}
            data = page._build_report_payload(score=80, terminology=terminology)
            self.assertEqual(data['terminology'], terminology)
            report = PitchReportWidget(data, lambda: None)
            report.resize(720, 900)
            report.show()
            report._set_active_tab('terminology')
            self.app.processEvents()
            self.assertLessEqual(report.minimumSizeHint().width(), 720)
            self.assertTrue(report._active_page.isVisible())
            labels = [label.text() for label in report._active_page.findChildren(QLabel)]
            self.assertIn('Корреляция', labels)
            self.assertTrue(any('Требует проверки' in label for label in labels))
        finally:
            if report:
                report.close()
                report.deleteLater()
            page.close()
            page.deleteLater()


if __name__ == '__main__':
    unittest.main()
