import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import main  # Configure Qt plugin paths on Windows before creating the application.

from PyQt5.QtWidgets import QApplication
from pages.rehearsal_chat import PitchReportWidget, DefenseCard, DefenseParagraph
from voice_charts import VoiceMetricChart


class VoiceReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def report(self, voice):
        return PitchReportWidget({'modelOutput': {'diagnosis': {'executiveSummary': 'Ответ DeepSeek.'}},
                                  'voiceAnalysis': voice}, lambda: None)

    def metric(self, metric_id='clarity', unit='score'):
        return {'id': metric_id, 'title': metric_id, 'unit': unit, 'available': True,
                'optimalThreshold': 0.7, 'aggregate': {'mean': 0.4, 'min': 0, 'max': 0.8},
                'series': [{'timeSec': 0, 'value': 0, 'band': 'poor'},
                           {'timeSec': 4, 'value': 0.8, 'band': 'good'}]}

    def test_voice_graphs_open_and_fit_at_both_window_widths(self):
        metrics = [self.metric(), self.metric('pace', 'wpm')]
        report = self.report({'available': True, 'overallVoiceScore': 0, 'metrics': metrics})
        try:
            self.assertIn(('voice', 'Голосовой анализ'), report.TABS)
            report._set_active_tab('voice')
            report.show()
            for width in (1280, 800):
                report.resize(width, report.height())
                self.app.processEvents()
                charts = report._active_page.findChildren(VoiceMetricChart)
                self.assertEqual(len(charts), 2)
                for chart, metric in zip(charts, metrics):
                    self.assertEqual(chart.metric, metric)
                    self.assertGreaterEqual(chart.height(), 200)
                    self.assertEqual(chart.points[0][:2], (0, 0))
                    card = chart.parentWidget()
                    self.assertIsInstance(card, DefenseCard)
                    self.assertLessEqual(chart.geometry().bottom(), card.height())
                    self.assertLessEqual(card.geometry().bottom(), report._active_page.height())
                    self.assertFalse(chart.grab().isNull())
            report._set_active_tab('passport')
            report._set_active_tab('voice')
            self.assertEqual(len(report._active_page.findChildren(VoiceMetricChart)), 2)
        finally:
            report.close()
            report.deleteLater()
            self.app.processEvents()

    def test_unavailable_voice_does_not_create_sample_graphs(self):
        report = self.report({'available': False, 'overallVoiceScore': 0, 'metrics': []})
        try:
            self.assertNotIn('voice', dict(report.TABS))
            self.assertFalse(report.findChildren(VoiceMetricChart))
        finally:
            report.deleteLater()
            self.app.processEvents()

    def test_metric_caption_shrinks_after_window_is_widened(self):
        caption = DefenseParagraph('Минимум: 39% · Максимум: 70%')
        try:
            narrow = caption.heightForWidth(70)
            caption.setFixedHeight(narrow)
            self.assertLess(caption.heightForWidth(800), narrow)
        finally:
            caption.deleteLater()
            self.app.processEvents()

    def test_single_point_and_invalid_points_do_not_break_painting(self):
        metric = self.metric()
        metric['series'] = [{'timeSec': 0, 'value': 0}, {'timeSec': 2, 'value': float('nan')},
                            {'timeSec': None, 'value': 0.4}, None]
        chart = VoiceMetricChart(metric)
        try:
            chart.resize(500, 210)
            self.assertEqual(len(chart.points), 1)
            self.assertFalse(chart.grab().isNull())
        finally:
            chart.deleteLater()
            self.app.processEvents()
