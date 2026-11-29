import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import main

from PyQt5.QtCore import QObject, pyqtSignal, QCoreApplication, QEvent
from PyQt5.QtWidgets import QApplication

from pages.rehearsal_chat import RehearsalChatPage, localize_job_stage


class FakeWorker(QObject):
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def start(self):
        pass


class QueueWaitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.page = RehearsalChatPage()
        self.page._session_id = 'session-1'
        self.page._job_id = 'job-1'
        self.page._clear_inner_layout()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.page._start_processing()

    def tearDown(self):
        self.page._reset_all()
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()

    def queued(self):
        self.page._job_status_loaded({'status': 'QUEUED', 'currentStage': 'QUEUED', 'progress': 0})

    def test_backend_failure_stops_polling_and_spinner(self):
        from PyQt5.QtCore import QTimer
        self.page._poll_timer = QTimer(self.page)
        self.page._poll_timer.start(2000)
        message = 'DeepSeek не ответил вовремя. Аудио сохранено.'
        with patch('pages.rehearsal_chat.show_toast'):
            self.page._job_status_loaded({'status': 'FAILED', 'progress': 65,
                'errorCode': 'MODEL_TIMEOUT', 'errorMessage': message})
        self.assertFalse(self.page._poll_timer.isActive())
        self.assertFalse(self.page._spin_timer.isActive())
        self.assertEqual(self.page._state, 'idle')
        self.assertIsNone(self.page._proc_card)

    def test_queued_job_shows_actual_stage_without_analysis_spinner(self):
        self.queued()
        self.assertEqual(self.page._proc_title.text(), localize_job_stage('QUEUED'))
        self.assertFalse(self.page._spin_timer.isActive())
        self.assertTrue(self.page._queue_wait_timer.isActive())

    def test_repeated_queue_status_does_not_restart_the_deadline(self):
        self.queued()
        timer_id = self.page._queue_wait_timer.timerId()
        self.queued()
        self.assertEqual(self.page._queue_wait_timer.timerId(), timer_id)

    def test_queue_deadline_stops_polling_and_preserves_the_job(self):
        with patch('pages.rehearsal_chat.ApiWorker', FakeWorker):
            self.page._start_polling()
            self.queued()
            self.page._queue_wait_timer.timeout.emit()
        self.assertEqual(self.page._state, 'waiting')
        self.assertEqual(self.page._job_id, 'job-1')
        self.assertFalse(self.page._poll_timer.isActive())
        self.assertFalse(self.page._spin_timer.isActive())
        self.assertFalse(self.page._proc_retry_button.isHidden())

    def test_running_asr_cancels_queue_deadline_and_shows_active_stage(self):
        self.queued()
        self.page._job_status_loaded({'status': 'RUNNING_ASR', 'currentStage': 'RUNNING_ASR'})
        self.assertFalse(self.page._queue_wait_timer.isActive())
        self.assertTrue(self.page._spin_timer.isActive())
        self.assertEqual(self.page._proc_title.text(), localize_job_stage('RUNNING_ASR'))

    def test_check_status_resumes_observation_without_creating_another_job(self):
        self.queued()
        self.page._queue_wait_timed_out()
        with patch('pages.rehearsal_chat.ApiWorker', FakeWorker), \
                patch('pages.rehearsal_chat.api.create_job') as create_job:
            self.page._resume_waiting_job()
        self.assertEqual(self.page._state, 'processing')
        self.assertEqual(self.page._job_id, 'job-1')
        self.assertTrue(self.page._poll_timer.isActive())
        self.assertTrue(self.page._queue_wait_timer.isActive())
        create_job.assert_not_called()

    def test_late_reply_does_not_restart_waiting_screen(self):
        with patch('pages.rehearsal_chat.ApiWorker', FakeWorker):
            self.page._start_polling()
        worker = self.page._poll_worker
        self.queued()
        self.page._queue_wait_timed_out()
        worker.succeeded.emit({'status': 'RUNNING_ASR'})
        self.assertEqual(self.page._state, 'waiting')
        self.assertFalse(self.page._spin_timer.isActive())

    def test_reply_for_previous_job_is_ignored(self):
        with patch('pages.rehearsal_chat.ApiWorker', FakeWorker):
            self.page._start_polling()
        worker = self.page._poll_worker
        self.page._job_id = 'job-2'
        worker.succeeded.emit({'status': 'FAILED', 'errorMessage': 'Old job'})
        self.assertEqual(self.page._state, 'processing')
        self.assertIsNotNone(self.page._proc_card)

    def test_backend_failure_stops_queue_timer(self):
        self.queued()
        with patch('pages.rehearsal_chat.show_toast'):
            self.page._job_status_loaded({'status': 'FAILED', 'errorMessage': 'ASR unavailable'})
        self.assertEqual(self.page._state, 'idle')
        self.assertFalse(self.page._queue_wait_timer.isActive())
        self.assertIsNone(self.page._proc_card)

    def test_reset_stops_queue_deadline(self):
        self.queued()
        self.page._reset_all()
        self.assertFalse(self.page._queue_wait_timer.isActive())
        self.assertEqual(self.page._state, 'idle')

    def test_server_unavailability_is_shown_without_waiting_for_queue_deadline(self):
        with patch('pages.rehearsal_chat.ApiWorker', FakeWorker):
            self.page._start_polling()
        self.page._job_status_loaded({
            'status': 'QUEUED', 'processingAvailable': False,
            'waitingReason': 'WORKERS_DISABLED', 'waitingMessage': 'Workers are disabled.',
        })
        self.assertEqual(self.page._state, 'waiting')
        self.assertEqual(self.page._proc_detail.text(), 'Workers are disabled.')
        self.assertFalse(self.page._queue_wait_timer.isActive())
        self.assertFalse(self.page._poll_timer.isActive())
        self.assertEqual(self.page._job_id, 'job-1')

    def test_creation_retry_reuses_saved_upload_and_processing_panel(self):
        self.page._job_id = None
        self.page._upload_id = 'saved-upload'
        panel = self.page._proc_card
        with patch('pages.rehearsal_chat.ApiWorker', FakeWorker):
            self.page._create_saved_audio_job()
            self.page._workers[-1].failed.emit('Analysis unavailable')
            self.assertEqual(self.page._state, 'waiting')
            self.assertIsNone(self.page._job_id)
            self.assertEqual(self.page._upload_id, 'saved-upload')
            with patch('pages.rehearsal_chat.api.create_job') as create_job, \
                    patch('pages.rehearsal_chat.api.upload_audio') as upload_audio:
                self.page._resume_waiting_job()
                self.page._workers[-1].fn()
                create_job.assert_called_once_with('session-1', 'saved-upload')
                upload_audio.assert_not_called()
        self.assertIs(self.page._proc_card, panel)

    def test_reopening_session_restores_retry_for_saved_audio_without_a_job(self):
        self.page._reset_all()
        self.page._session_id = 'session-1'
        with patch.object(self.page, '_apply_open_scroll_position'):
            self.page._restore_backend_session_loaded({
                'session': {'sessionId': 'session-1', 'title': 'Saved audio'},
                'uploads': [{'uploadId': 'saved-upload', 'originalFilename': 'audio.wav', 'sizeBytes': 10}],
                'jobs': [], 'reports': [],
            })
        self.assertEqual(self.page._state, 'waiting')
        self.assertEqual(self.page._upload_id, 'saved-upload')
        self.assertIsNone(self.page._job_id)
        self.assertFalse(self.page._proc_retry_button.isHidden())

    def test_waiting_message_fits_when_window_is_narrow(self):
        self.queued()
        self.page._queue_wait_timed_out()
        self.page.resize(800, 720)
        self.page.show()
        for _ in range(5):
            self.app.processEvents()
        label = self.page._proc_detail
        self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))


if __name__ == '__main__':
    unittest.main()
