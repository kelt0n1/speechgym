# pages/rehearsal_chat.py — Rehearsal chat / upload / analysis page

from collections import defaultdict
from copy import deepcopy
import os
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QSizePolicy, QFileDialog, QProgressBar,
    QGridLayout, QStyle
)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer, QPoint, QLineF, QRectF, QRect
from PyQt5.QtGui import QFont, QDragEnterEvent, QDropEvent, QPainter, QColor, QPen, QPainterPath

from styles import (C, BTN_OUTLINE_SM, BTN_PRIMARY,
                     BTN_WHITE_TRANSPARENT, PROGRESS_STYLE, apply_scroll_area_theme)
from api_client import ApiWorker, api
from report_content import model_sections, blocks as model_blocks
from voice_charts import VoiceMetricChart, metric_points, number as voice_number, format_value as voice_value
from session_settings import (
    SessionSettingsDialog,
    format_duration_text,
    session_prompt_signature,
    session_prompt_text,
)
from widgets import (Card, BadgePill, ScoreCircle, SmallScoreCircle,
                     NumberCircle, Separator, Switch, make_label, show_toast)

MAX_UPLOAD_SIZE_MB = 100
MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
ALLOWED_AUDIO_EXTENSIONS = ('.mp3', '.wav', '.m4a', '.mp4', '.aac', '.flac', '.ogg', '.opus', '.webm', '.mov', '.mkv', '.avi')
QUEUE_WAIT_TIMEOUT_SEC = max(1, int(os.getenv('SPEECHGYM_QUEUE_WAIT_TIMEOUT_SEC', '60')))

BACKEND_STAGE_LABELS = {
    'UPLOADED': 'Файл загружен...',
    'QUEUED': 'Задача в очереди...',
    'PENDING': 'Ожидаем запуск анализа...',
    'CREATED': 'Подготавливаем анализ...',
    'STARTED': 'Анализ запущен...',
    'PROCESSING': 'Идет обработка...',
    'TRANSCRIBING': 'Распознаем аудио...',
    'TRANSCRIPTION': 'Распознаем аудио...',
    'RUNNING_ASR': 'Распознаем аудио...',
    'RUNNING_NLP': 'DeepSeek анализирует содержание доклада...',
    'RUNNING_VOICE': 'Обрабатываем доклад: DeepSeek и голосовой анализ...',
    'RUNNING_REPORT': 'Формируем отчет...',
    'ANALYZING': 'Анализируем запись...',
    'REPORTING': 'Формируем отчет...',
    'GENERATING_REPORT': 'Формируем отчет...',
    'DONE': 'Анализ завершен',
    'COMPLETED': 'Анализ завершен',
    'SUCCESS': 'Анализ завершен',
    'FAILED': 'Анализ завершился с ошибкой',
    'ERROR': 'Анализ завершился с ошибкой',
}
BACKEND_STAGE_SUBSTRINGS = (
    ('transcrib', 'Распознаем аудио...'),
    ('report', 'Формируем отчет...'),
    ('analy', 'Анализируем запись...'),
    ('process', 'Идет обработка...'),
    ('queue', 'Задача в очереди...'),
    ('wait', 'Ожидаем запуск анализа...'),
)
BACKEND_MESSAGE_TRANSLATIONS = {
    'Unable to transcribe audio with ASR service.': 'Не удалось распознать аудио через ASR-сервис.',
    'Analysis completed with error.': 'Анализ завершился с ошибкой.',
}
BACKEND_MESSAGE_SUBSTRINGS = (
    ('Connection refused', 'Сервис обработки аудио временно недоступен. Попробуйте снова через несколько secунд.'),
    ('timed out', 'Сервис обработки аудио не ответил вовремя. Попробуйте еще раз.'),
)


def localize_backend_message(text) -> str:
    message = str(text or '').strip()
    if not message:
        return ''
    if message in BACKEND_MESSAGE_TRANSLATIONS:
        return BACKEND_MESSAGE_TRANSLATIONS[message]
    for needle, translation in BACKEND_MESSAGE_SUBSTRINGS:
        if needle.lower() in message.lower():
            return translation
    return message


def localize_job_stage(stage) -> str:
    raw_stage = str(stage or '').strip()
    if not raw_stage:
        return 'Идет обработка...'
    normalized = raw_stage.upper().replace(' ', '_').replace('-', '_')
    if normalized in BACKEND_STAGE_LABELS:
        return BACKEND_STAGE_LABELS[normalized]
    lowered = raw_stage.lower()
    for needle, translation in BACKEND_STAGE_SUBSTRINGS:
        if needle in lowered:
            return translation
    return raw_stage

class ChatBubbleUser(QFrame):
    _uid = 0

    def __init__(self, text, parent=None):
        super().__init__(parent)
        ChatBubbleUser._uid += 1
        name = f'CBU{ChatBubbleUser._uid}'
        self.setObjectName(name)
        self.setStyleSheet(f"""
            QFrame#{name} {{
                background: {C['indigo_600']};
                border-radius: 16px;
                border-top-right-radius: 4px;
            }}
        """)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self.setMaximumWidth(500)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet('color: white; font-size: 14px; background: transparent; border: none;')
        lay.addWidget(lbl)


class ChatBubbleAI(QFrame):
    _uid = 0

    def __init__(self, text, parent=None):
        super().__init__(parent)
        ChatBubbleAI._uid += 1
        name = f'CBAI{ChatBubbleAI._uid}'
        self.setObjectName(name)
        self.setStyleSheet(f"""
            QFrame#{name} {{
                background: {C['white']};
                border: 1px solid {C['slate_200']};
                border-radius: 16px;
                border-top-left-radius: 4px;
            }}
        """)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self.setMaximumWidth(500)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f'color: {C["slate_700"]}; font-size: 14px; '
                          f'background: transparent; border: none;')
        lay.addWidget(lbl)


# ── PDF Report preview ─────────────────────────────────────────────────────────
class DefenseParagraph(QLabel):
    """A selectable paragraph that never compresses below its wrapped text."""
    def __init__(self, text, parent=None):
        super().__init__(str(text), parent)
        self.setWordWrap(True)
        self.setTextFormat(Qt.PlainText)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

    def heightForWidth(self, width):
        # QLabel's default result is clamped to the previous fixed height. Measure
        # the text itself so a paragraph can shrink again after a narrow layout.
        self.ensurePolished()
        margins = self.contentsMargins()
        inset = 2 * self.margin()
        available = max(1, width - margins.left() - margins.right() - inset)
        bounds = self.fontMetrics().boundingRect(QRect(0, 0, available, 1000000),
                                                Qt.TextWordWrap | Qt.TextExpandTabs, self.text())
        return max(self.fontMetrics().height(), bounds.height()) + margins.top() + margins.bottom() + inset + 2

    def resizeEvent(self, event):
        super().resizeEvent(event)
        height = self.heightForWidth(max(1, self.width()))
        if height > 0 and (height != self.minimumHeight() or height != self.maximumHeight()):
            self.setFixedHeight(height)


class DefenseCard(QFrame):
    _counter = 0

    def __init__(self, palette):
        super().__init__()
        DefenseCard._counter += 1
        name = f'DefenseCard{DefenseCard._counter}'
        self.setObjectName(name)
        self.setStyleSheet(f"QFrame#{name} {{ background:{palette['bg']}; border:1px solid {palette['border']}; border-radius:16px; }}")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        layout = self.layout()
        if layout is None:
            return
        margins = layout.contentsMargins()
        width = max(20, self.contentsRect().width() - margins.left() - margins.right())
        total = margins.top() + margins.bottom() + max(0, layout.count() - 1) * layout.spacing()
        for index in range(layout.count()):
            label = layout.itemAt(index).widget()
            if isinstance(label, QLabel):
                height = max(1, label.heightForWidth(width))
                label.setFixedHeight(height)
                total += height
            elif label is not None:
                total += max(label.minimumHeight(), label.sizeHint().height())
        if total != self.minimumHeight() or total != self.maximumHeight():
            self.setFixedHeight(total)


class PitchReportWidget(QFrame):
    """Show the saved DeepSeek response and available measured voice metrics."""
    def __init__(self, data: dict, on_download, parent=None):
        super().__init__(parent)
        self._data = deepcopy(data or {})
        sections = model_sections(self._data)
        voice = self._data.get('voiceAnalysis') or {}
        voice_metrics = [metric for metric in voice.get('metrics') or []
                         if isinstance(metric, dict) and metric.get('available')
                         and (metric_points(metric) or voice_number((metric.get('aggregate') or {}).get('mean')) is not None)]
        if voice.get('available') and voice_metrics:
            sections.append(('voice', 'Голосовой анализ', voice))
        self.TABS = tuple((key, title) for key, title, _ in sections)
        self._active_tab = self.TABS[0][0] if self.TABS else ''
        self._active_page = None
        self._tab_buttons = {}
        self._tab_pages = {}
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet(f'QFrame {{ background:{C["white"]}; border:none; }}')
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._report_header = QFrame()
        header = QVBoxLayout(self._report_header)
        header.setContentsMargins(24, 22, 24, 18)
        header.setSpacing(14)
        row = QHBoxLayout()
        title = QVBoxLayout()
        title.addWidget(make_label('SpeechThesis', size=11, color=C['slate_500']))
        title.addWidget(make_label(self._data.get('reportTitle') or 'Разбор выступления', size=22, weight=QFont.Bold, wrap=True))
        row.addLayout(title, 1)
        button = QPushButton('Сохранить PDF')
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(BTN_OUTLINE_SM)
        button.setFixedHeight(36)
        button.clicked.connect(on_download)
        row.addWidget(button, 0, Qt.AlignTop)
        header.addLayout(row)
        self._tabs_layout = QGridLayout()
        self._tabs_layout.setSpacing(8)
        for key, caption in self.TABS:
            tab = QPushButton(caption)
            tab.setFixedHeight(38)
            tab.setCursor(Qt.PointingHandCursor)
            tab.clicked.connect(lambda checked=False, key=key: self._set_active_tab(key))
            self._tab_buttons[key] = tab
        if len(self.TABS) > 1:
            header.addLayout(self._tabs_layout)
        else:
            for tab in self._tab_buttons.values():
                tab.hide()
        root.addWidget(self._report_header)
        self.content_host = QWidget()
        self.content_layout = QVBoxLayout(self.content_host)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.content_host)
        for key, caption, content in sections:
            page = QWidget(self.content_host)
            layout = QVBoxLayout(page)
            layout.setContentsMargins(24, 12, 24, 20)
            layout.setSpacing(14)
            layout.setAlignment(Qt.AlignTop)
            blocks = self._voice_blocks(content, voice_metrics) if key == 'voice' else [
                (heading, paragraphs, None) for heading, paragraphs in model_blocks(content)]
            for heading, paragraphs, metric in blocks:
                if not paragraphs and metric is None:
                    continue
                card = DefenseCard({'bg': C['slate_50'], 'border': C['slate_200']})
                body = QVBoxLayout(card)
                body.setContentsMargins(18, 18, 18, 18)
                body.setSpacing(10)
                if heading:
                    label = DefenseParagraph(heading)
                    label.setStyleSheet(f'font-size:17px;font-weight:700;color:{C["slate_900"]};border:none;background:transparent;')
                    body.addWidget(label)
                for paragraph in paragraphs:
                    label = DefenseParagraph(paragraph)
                    label.setStyleSheet(f'font-size:14px;color:{C["slate_700"]};border:none;background:transparent;')
                    body.addWidget(label)
                if metric is not None and metric_points(metric):
                    body.addWidget(VoiceMetricChart(metric))
                layout.addWidget(card)
            self._tab_pages[key] = page
            page.hide()
        self._report_footer = QFrame()
        footer = QHBoxLayout(self._report_footer)
        footer.setContentsMargins(24, 12, 24, 16)
        footer.addWidget(make_label('DeepSeek', size=11, color=C['slate_500']))
        root.addWidget(self._report_footer)
        if self.TABS:
            self._set_active_tab(self._active_tab)
        else:
            self.hide()
        QTimer.singleShot(0, self._sync_active_tab_height)

    @staticmethod
    def _voice_blocks(voice, metrics):
        blocks = []
        score = voice_number(voice.get('overallVoiceScore'))
        if score is not None:
            paragraphs = [f'Акустический показатель: {score:g}/100']
            diagnostics = voice.get('diagnostics') or {}
            if diagnostics.get('segmentsUsed') is not None:
                paragraphs.append(f'Проанализировано фрагментов: {diagnostics["segmentsUsed"]}')
            blocks.append(('Голосовой анализ', paragraphs, None))
        for metric in metrics:
            aggregate = metric.get('aggregate') or {}
            unit = metric.get('unit')
            paragraphs = []
            mean = voice_value(aggregate.get('mean'), unit)
            if mean:
                paragraphs.append(f'Среднее: {mean}')
            low, high = voice_value(aggregate.get('min'), unit), voice_value(aggregate.get('max'), unit)
            if low and high:
                paragraphs.append(f'Минимум: {low} · Максимум: {high}')
            threshold = voice_value(metric.get('optimalThreshold', metric.get('optimal_threshold')), unit)
            if threshold:
                paragraphs.append(f'Ориентир (пунктир): {threshold}')
            blocks.append((str(metric.get('title') or metric.get('id') or ''), paragraphs, metric))
        return blocks

    def _set_active_tab(self, tab_key):
        if tab_key not in self._tab_pages:
            return
        self._active_tab = tab_key
        for key, page in self._tab_pages.items():
            if key != tab_key:
                self.content_layout.removeWidget(page)
                page.hide()
        self._active_page = self._tab_pages[tab_key]
        self.content_layout.addWidget(self._active_page)
        self._active_page.show()
        self._refresh_tab_buttons()
        self._sync_active_tab_height()
        QTimer.singleShot(0, self._sync_active_tab_height)

    def _refresh_tab_buttons(self):
        if len(self.TABS) < 2:
            return
        columns = 3 if self.width() >= 800 else 2
        for index, (key, _) in enumerate(self.TABS):
            tab = self._tab_buttons[key]
            self._tabs_layout.addWidget(tab, index // columns, index % columns)
            active = key == self._active_tab
            tab.setStyleSheet(f'QPushButton {{ background:{C["indigo_600"] if active else C["slate_50"]}; color:{"#FFFFFF" if active else C["slate_700"]};border:1px solid {C["slate_200"]};border-radius:9px;padding:6px 10px;font-weight:600; }}')

    def _sync_active_tab_height(self):
        page = self._active_page
        if page is None:
            return
        width = max(100, self.contentsRect().width())
        layout = page.layout()
        margins = layout.contentsMargins()
        card_width = max(50, width - margins.left() - margins.right())
        height = margins.top() + margins.bottom() + max(0, layout.count() - 1) * layout.spacing()
        for index in range(layout.count()):
            card = layout.itemAt(index).widget()
            body = card.layout()
            cm = body.contentsMargins()
            inner = max(20, card_width - cm.left() - cm.right())
            card_height = cm.top() + cm.bottom() + max(0, body.count() - 1) * body.spacing()
            for number in range(body.count()):
                label = body.itemAt(number).widget()
                line_height = (max(1, label.heightForWidth(inner)) if isinstance(label, QLabel)
                               else max(label.minimumHeight(), label.sizeHint().height()))
                label.resize(inner, line_height)
                label.setFixedHeight(line_height)
                card_height += line_height
            card.resize(card_width, card_height)
            card.setFixedHeight(card_height)
            height += card_height
        page.setFixedHeight(height)
        self.content_host.setFixedHeight(height)
        self._report_header.layout().activate()
        self._report_footer.layout().activate()
        header = self._report_header.sizeHint().height()
        footer = self._report_footer.sizeHint().height()
        self._report_header.setFixedHeight(header)
        self._report_footer.setFixedHeight(footer)
        self.setFixedHeight(header + height + footer)
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_report_footer'):
            self._refresh_tab_buttons()
            self._sync_active_tab_height()



class UploadZone(QFrame):
    file_selected = pyqtSignal(str)
    _uid = 0

    def __init__(self, parent=None):
        super().__init__(parent)
        UploadZone._uid += 1
        self._name = f'UploadZone{UploadZone._uid}'
        self.setObjectName(self._name)
        self.setAcceptDrops(True)
        self._idle_style = f"""
            QFrame#{self._name} {{
                background: {C['white']};
                border: 2px dashed {C['slate_300']};
                border-radius: 16px;
            }}
        """
        self._hover_style = f"""
            QFrame#{self._name} {{
                background: {C['indigo_50']};
                border: 2px dashed {C['indigo_400']};
                border-radius: 16px;
            }}
        """
        self.setStyleSheet(self._idle_style)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 40, 40, 40)
        lay.setSpacing(14)
        lay.setAlignment(Qt.AlignCenter)

        icon_box = QLabel('⬆')
        icon_box.setAlignment(Qt.AlignCenter)
        icon_box.setFixedSize(64, 64)
        icon_box.setStyleSheet(f"""
            background: {C['slate_100']};
            border-radius: 16px;
            font-size: 28px;
            color: {C['slate_400']};
            border: none;
        """)
        lay.addWidget(icon_box, 0, Qt.AlignCenter)

        lay.addWidget(make_label('Загрузите запись выступления', size=17,
                                 weight=QFont.DemiBold, color=C['slate_900'],
                                 align=Qt.AlignHCenter))
        lay.addWidget(make_label('Перетащите аудио или видео сюда или выберите файл',
                                 size=14, color=C['slate_600'], align=Qt.AlignHCenter))

        btn = QPushButton('⬆  Выбрать файл')
        btn.setStyleSheet(BTN_PRIMARY)
        btn.setFixedHeight(40)
        btn.setFixedWidth(160)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self._open_dialog)
        lay.addWidget(btn, 0, Qt.AlignCenter)

        lay.addWidget(make_label('Аудио и видео · MP3, WAV, M4A, MP4, MOV, WEBM · До 100 МБ',
                                 size=12, color=C['slate_500'], align=Qt.AlignHCenter))
    def _open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Выберите запись выступления', '',
            'Аудио и видео (*.mp3 *.wav *.m4a *.mp4 *.aac *.flac *.ogg *.opus *.webm *.mov *.mkv *.avi);;Все файлы (*)'
        )
        if path:
            self.file_selected.emit(path)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet(self._hover_style)

    def dragLeaveEvent(self, event):
        self.setStyleSheet(self._idle_style)

    def dropEvent(self, event: QDropEvent):
        self.setStyleSheet(self._idle_style)
        urls = event.mimeData().urls()
        if urls:
            self.file_selected.emit(urls[0].toLocalFile())


# ── Main page ─────────────────────────────────────────────────────────────────
class RehearsalChatPage(QWidget):
    navigate = pyqtSignal(str, object)
    settings_save_available_changed = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.setObjectName('RehearsalChatPage')
        self.setStyleSheet(f'QWidget#RehearsalChatPage {{ background: {C["slate_50"]}; }}')
        self._config = {}
        self._state = 'idle'   # idle | uploading | processing | waiting | success | error
        self._progress = 0
        self._messages = []
        self._workers = []
        self._session_id = None
        self._job_id = None
        self._upload_id = None
        self._report_id = None
        self._poll_timer = None
        self._polling = False
        self._poll_worker = None
        self._queue_wait_timer = QTimer(self)
        self._queue_wait_timer.setSingleShot(True)
        self._queue_wait_timer.setInterval(QUEUE_WAIT_TIMEOUT_SEC * 1000)
        self._queue_wait_timer.timeout.connect(self._queue_wait_timed_out)
        self._current_pdf_path = None
        self._view_token = 0
        self._upload_zone = None
        self._has_attempts = False
        self._session = {}
        self._settings_prompt_widget = None
        self._settings_prompt_signature = None
        self._settings_busy = False
        self._scroll_request_id = 0
        self._pending_open_scroll_widget = None
        self._pending_open_scroll_to_bottom = False
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header ────────────────────────────────────────────────
        self.header = QFrame()
        self.header.setFixedHeight(60)
        self.header.setStyleSheet(
            f"background: {C['white']}; border-bottom: 1px solid {C['slate_200']};"
        )
        h_lay = QHBoxLayout(self.header)
        h_lay.setContentsMargins(20, 0, 20, 0)
        h_lay.setSpacing(12)

        btn_back = QPushButton('← Назад к панели')
        btn_back.setStyleSheet(f"""
            QPushButton {{
                background: {C['slate_100']};
                color: {C['slate_800']};
                border: 1px solid {C['slate_200']};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 13px;
                font-weight: 600;
                text-align: left;
            }}
            QPushButton:hover {{
                background: {C['slate_200']};
                border-color: {C['slate_300']};
            }}
            QPushButton:pressed {{
                background: {C['slate_300']};
            }}
        """)
        btn_back.setFixedHeight(32)
        btn_back.setCursor(Qt.PointingHandCursor)
        btn_back.clicked.connect(self._go_back)

        divider = QFrame()
        divider.setFrameShape(QFrame.VLine)
        divider.setStyleSheet(f'color: {C["slate_200"]}; background: {C["slate_200"]};')
        divider.setFixedWidth(1)

        self.header_title = make_label('Сессия выступления', size=14,
                                       weight=QFont.DemiBold, color=C['slate_900'])
        self.header_sub = make_label('', size=13, color=C['slate_500'])

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(self.header_title)
        title_col.addWidget(self.header_sub)

        self.btn_edit_settings = QPushButton('Изменить настройки')
        self.btn_edit_settings.setStyleSheet(BTN_OUTLINE_SM)
        self.btn_edit_settings.setFixedHeight(32)
        self.btn_edit_settings.setCursor(Qt.PointingHandCursor)
        self.btn_edit_settings.setEnabled(False)
        self.btn_edit_settings.clicked.connect(self._open_settings_dialog)

        h_lay.addWidget(btn_back)
        h_lay.addWidget(divider)
        h_lay.addLayout(title_col)
        h_lay.addStretch()
        h_lay.addWidget(self.btn_edit_settings)

        root.addWidget(self.header)

        # ── Chat scroll area ───────────────────────────────────────
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        apply_scroll_area_theme(self.scroll, C['slate_50'])

        self.chat_widget = QWidget()
        self.chat_widget.setStyleSheet(f'background: {C["slate_50"]};')
        self.chat_layout = QVBoxLayout(self.chat_widget)
        self.chat_layout.setContentsMargins(0, 0, 0, 0)
        self.chat_layout.setSpacing(0)

        # Inner centering wrapper
        self.inner = QWidget()
        self.inner.setStyleSheet('background: transparent;')
        self.inner.setMaximumWidth(900)
        self.inner_lay = QVBoxLayout(self.inner)
        self.inner_lay.setContentsMargins(40, 32, 40, 32)
        self.inner_lay.setSpacing(18)

        self.chat_layout.addStretch()
        h_wrap = QHBoxLayout()
        h_wrap.addStretch()
        h_wrap.addWidget(self.inner, 2)
        h_wrap.addStretch()
        self.chat_layout.addLayout(h_wrap)

        self.scroll.setWidget(self.chat_widget)
        self.scroll.verticalScrollBar().rangeChanged.connect(self._on_open_scroll_range_changed)
        root.addWidget(self.scroll, 1)

        # Default: empty state
        self._show_empty_state()

    # ── Navigation / data loading ──────────────────────────────────
    def load_data(self, data: dict):
        self._view_token += 1
        self._reset_all()
        self._config = data or {}
        self._session = dict(self._config.get('session') or {})
        self._session_id = self._config.get('sessionId') or self._config.get('session', {}).get('sessionId')
        self.btn_edit_settings.setEnabled(bool(self._session_id))
        self.btn_edit_settings.setText('Изменить настройки')

        if self._session_id:
            self._apply_session_header(self._session or {
                'title': self._config.get('title', 'Сессия выступления'),
                'goal': self._config.get('goal', ''),
                'scenario': self._config.get('goal', ''),
            })
            self._restore_backend_session(self._view_token)
            return

        rehearsal = self._config.get('rehearsal', {})
        self._apply_session_header(rehearsal)
        self.btn_edit_settings.setEnabled(False)
        self._load_existing(rehearsal)

    def showEvent(self, event):
        super().showEvent(event)
        if self._pending_open_scroll_to_bottom or self._pending_open_scroll_widget is not None:
            self._apply_open_scroll_position(self._pending_open_scroll_widget)

    def _on_open_scroll_range_changed(self, _minimum, _maximum):
        if self._pending_open_scroll_to_bottom or self._pending_open_scroll_widget is not None:
            self._apply_open_scroll_position(self._pending_open_scroll_widget)

    def _set_settings_busy(self, busy: bool):
        self._settings_busy = busy
        self.btn_edit_settings.setEnabled(bool(self._session_id) and not busy)
        self.btn_edit_settings.setText('Сохранение...' if busy else 'Изменить настройки')

    def _is_analysis_active(self) -> bool:
        return self._state in ('uploading', 'processing', 'waiting')

    def _set_state(self, state: str):
        was_save_available = not self._is_analysis_active()
        self._state = state
        is_save_available = not self._is_analysis_active()
        if was_save_available != is_save_available:
            self.settings_save_available_changed.emit(is_save_available)

    def _open_settings_dialog(self):
        if not self._session_id or self._settings_busy:
            return

        save_disabled_reason = 'Сохранение настроек будет доступно после завершения анализа.'
        dialog = SessionSettingsDialog(self, self._session or {
            'title': self.header_title.text(),
            'goal': self.header_sub.text(),
        }, compact=True, save_enabled=not self._is_analysis_active(), save_disabled_reason=save_disabled_reason)
        self.settings_save_available_changed.connect(dialog.set_save_enabled)
        try:
            if dialog.exec_() != dialog.Accepted:
                return
        finally:
            self.settings_save_available_changed.disconnect(dialog.set_save_enabled)

        self._set_settings_busy(True)
        session_id = self._session_id
        self._start_session_worker(
            session_id,
            lambda: api.update_session(session_id, dialog.payload()),
            self._settings_updated,
            self._settings_update_failed,
        )

    def _settings_updated(self, session: dict):
        self._set_settings_busy(False)
        self._session = dict(session or {})
        self._config['session'] = dict(self._session)
        self._config['title'] = self._session.get('title') or self._config.get('title', '')
        self._config['goal'] = self._session.get('goal') or self._config.get('goal', '')
        self._apply_session_header(self._session)
        if not self._has_attempts:
            self._ensure_settings_prompt_visible()
        show_toast(self, 'Настройки проекта обновлены.', 'success')

    def _settings_update_failed(self, message: str):
        self._set_settings_busy(False)
        show_toast(self, localize_backend_message(message), 'error')

    def _go_back(self):
        self.navigate.emit('dashboard', {'refresh': True})

    def _guarded_callback(self, token, callback):
        def wrapped(*args):
            if token != self._view_token:
                return
            callback(*args)
        return wrapped

    def _guarded_session_callback(self, session_id, callback):
        expected_session_id = str(session_id or '')

        def wrapped(*args):
            if expected_session_id != str(self._session_id or ''):
                return
            callback(*args)
        return wrapped

    def _start_worker(self, fn, on_success, on_failure=None, token=None):
        view_token = self._view_token if token is None else token
        worker = ApiWorker(fn, self)
        worker.succeeded.connect(self._guarded_callback(view_token, on_success))
        if on_failure is None:
            on_failure = self._pipeline_failed
        worker.failed.connect(self._guarded_callback(view_token, on_failure))
        worker.finished.connect(lambda: self._forget_worker(worker))
        self._workers.append(worker)
        worker.start()
        return worker

    def _start_session_worker(self, session_id, fn, on_success, on_failure=None):
        worker = ApiWorker(fn, self)
        worker.succeeded.connect(self._guarded_session_callback(session_id, on_success))
        if on_failure is None:
            on_failure = self._pipeline_failed
        worker.failed.connect(self._guarded_session_callback(session_id, on_failure))
        worker.finished.connect(lambda: self._forget_worker(worker))
        self._workers.append(worker)
        worker.start()
        return worker

    def _clear_inner_layout(self):
        self._upload_zone = None
        self._settings_prompt_widget = None
        self._settings_prompt_signature = None
        while self.inner_lay.count():
            item = self.inner_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _remove_trailing_spacers(self):
        while self.inner_lay.count():
            last_index = self.inner_lay.count() - 1
            item = self.inner_lay.itemAt(last_index)
            if not item or not item.spacerItem():
                return
            self.inner_lay.takeAt(last_index)

    def _remove_upload_zone(self):
        if self._upload_zone is not None:
            self.inner_lay.removeWidget(self._upload_zone)
            self._upload_zone.deleteLater()
            self._upload_zone = None
        self._remove_trailing_spacers()

    def _append_content_widget(self, widget, before_upload_zone=False):
        if before_upload_zone and self._upload_zone is not None:
            index = self.inner_lay.indexOf(self._upload_zone)
            if index >= 0:
                self.inner_lay.insertWidget(index, widget)
                return

        index = self.inner_lay.count()
        if index > 0 and self.inner_lay.itemAt(index - 1).spacerItem():
            index -= 1
        self.inner_lay.insertWidget(index, widget)

    def _add_upload_zone(self):
        self._remove_upload_zone()
        upload_zone = UploadZone()
        upload_zone.file_selected.connect(self._on_file_selected)
        self._upload_zone = upload_zone
        self.inner_lay.addWidget(upload_zone)
        self.inner_lay.addStretch()

    def _add_user_message(self, text: str, *, scroll=True, before_upload_zone=False):
        user_row = QHBoxLayout()
        user_row.addStretch()
        user_row.addWidget(ChatBubbleUser(text))
        user_widget = QWidget()
        user_widget.setStyleSheet('background: transparent;')
        user_widget.setLayout(user_row)
        self._append_content_widget(user_widget, before_upload_zone=before_upload_zone)
        if scroll:
            self._request_scroll_to_bottom()
        return user_widget

    def _add_ai_message(self, text: str):
        ai_row = QHBoxLayout()
        ai_icon = QLabel('âœ¦')
        ai_icon.setFixedSize(32, 32)
        ai_icon.setAlignment(Qt.AlignCenter)
        ai_icon.setStyleSheet(f"""
            background: {C['indigo_100']};
            border-radius: 8px;
            font-size: 15px;
            color: {C['indigo_600']};
            border: none;
        """)
        ai_row.addWidget(ai_icon, 0, Qt.AlignTop)
        ai_row.addWidget(ChatBubbleAI(text))
        ai_row.addStretch()
        ai_w = QWidget()
        ai_w.setStyleSheet('background: transparent;')
        ai_w.setLayout(ai_row)
        self.inner_lay.addWidget(ai_w)

    def _apply_session_header(self, session: dict):
        title = str(session.get('title') or 'Сессия выступления').strip()
        subtitle = str(session.get('goal') or session.get('scenario') or '').strip()
        if ' '.join(subtitle.split()).casefold() == ' '.join(title.split()).casefold():
            subtitle = ''
        self.header_title.setText(title)
        self.header_sub.setText(subtitle)
        self.header_sub.setVisible(bool(subtitle))

    def _ensure_settings_prompt_visible(self, *, scroll=False):
        prompt_text = session_prompt_text(self._session, compact=True)
        if not prompt_text:
            self._remove_settings_prompt()
            return

        signature = session_prompt_signature(self._session, compact=True)
        if self._settings_prompt_widget is not None and self._settings_prompt_signature == signature:
            return

        self._remove_settings_prompt()
        self._settings_prompt_signature = signature
        self._settings_prompt_widget = self._add_user_message(
            prompt_text,
            scroll=scroll,
            before_upload_zone=True,
        )

    def _remove_settings_prompt(self):
        if self._settings_prompt_widget is None:
            self._settings_prompt_signature = None
            return

        self.inner_lay.removeWidget(self._settings_prompt_widget)
        self._settings_prompt_widget.deleteLater()
        self._settings_prompt_widget = None
        self._settings_prompt_signature = None

    def _build_upload_message(self, filename: str, size_str: str) -> str:
        settings_text = session_prompt_text(self._session, compact=True)
        file_text = f'Файл: {filename} ({size_str})'
        if not settings_text:
            return file_text
        return f'{settings_text}\n\n{file_text}'

    def _add_upload_message(self, filename: str, size_str: str, *, scroll=True):
        self._has_attempts = True
        self._add_user_message(self._build_upload_message(filename, size_str), scroll=scroll)

    def _show_session_ready_state(self):
        self._clear_inner_layout()
        self._has_attempts = False
        self._add_upload_zone()
        self._ensure_settings_prompt_visible()

    def _add_report_widget(self, report_data: dict, report_id: str):
        report = PitchReportWidget(
            report_data,
            lambda report_id=report_id: self._on_download_pdf(report_id),
        )
        self.inner_lay.addWidget(report, 0, Qt.AlignTop)
        return report

    def _show_status_state(self, title: str, body: str):
        self._clear_inner_layout()
        wrapper = QWidget()
        wrapper.setStyleSheet('background: transparent;')
        layout = QVBoxLayout(wrapper)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignCenter)

        icon_lbl = QLabel('âœ¦')
        icon_lbl.setAlignment(Qt.AlignCenter)
        icon_lbl.setFixedSize(64, 64)
        icon_lbl.setStyleSheet(f"""
            background: {C['indigo_100']};
            border-radius: 16px;
            font-size: 30px;
            color: {C['indigo_600']};
            border: none;
        """)
        layout.addWidget(icon_lbl, 0, Qt.AlignCenter)
        layout.addWidget(make_label(title, size=20, weight=QFont.DemiBold,
                                    color=C['slate_900'], align=Qt.AlignHCenter))
        layout.addWidget(make_label(body, size=14, color=C['slate_600'],
                                    align=Qt.AlignHCenter, wrap=True))
        self._add_to_chat(wrapper)
        self.inner_lay.addStretch()

    def _restore_backend_session(self, token: int):
        self._show_status_state(
            'Загрузка статуса выступления',
            'Проверяем загрузки, задачи анализа и отчеты для этой сессии.',
        )
        self._start_worker(
            lambda: self._fetch_backend_session_state(self._session_id),
            self._restore_backend_session_loaded,
            self._restore_backend_session_failed,
            token=token,
        )

    def _fetch_backend_session_state(self, session_id: str) -> dict:
        return {
            'session': api.get_session(session_id),
            'uploads': api.list_uploads(session_id),
            'jobs': api.list_jobs(session_id),
            'reports': api.list_reports(session_id),
        }

    def _restore_backend_session_loaded(self, payload: dict):
        if self._state in ('uploading', 'processing'):
            return

        session = payload.get('session') or {}
        self._session = dict(session)
        attempts = self._build_attempts(
            payload.get('uploads') or [],
            payload.get('jobs') or [],
            payload.get('reports') or [],
        )
        active_job_id = self._find_latest_active_job_id(attempts)
        latest_attempt = attempts[-1] if attempts else {}
        pending_upload_id = str((latest_attempt.get('upload') or {}).get('uploadId') or '') \
            if latest_attempt and not latest_attempt.get('job') and not latest_attempt.get('report') else ''
        if pending_upload_id:
            active_job_id = ''

        self._apply_session_header(session or {
                'title': self.header_title.text() or 'Сессия выступления',
            'goal': self.header_sub.text(),
            'scenario': self.header_sub.text(),
        })

        if not attempts:
            self._show_session_ready_state()
            return

        self._cancel_pending_scroll()
        self.setUpdatesEnabled(False)
        try:
            self._clear_inner_layout()
            self._has_attempts = False

            for attempt in attempts:
                upload = attempt.get('upload') or {}
                job = attempt.get('job') or {}
                report = attempt.get('report') or {}
                self._render_uploaded_bubble(upload, scroll=False)

                if report:
                    report_id = str(report.get('reportId') or '')
                    self._report_id = report_id or self._report_id
                    self._add_ai_message('Анализ завершен. Ниже ваш подробный отчет с обратной связью.')
                    self._add_report_widget(self._map_report(report), report_id)
                    continue

                if not job:
                    if str(upload.get('uploadId') or '') == pending_upload_id:
                        self._upload_id = pending_upload_id
                        self._job_id = None
                        self._start_processing()
                        self._show_waiting_status('Запись сохранена',
                            'Анализ этой записи еще не запущен. Можно повторить запуск без загрузки нового файла.')
                    else:
                        self._add_ai_message('Запись загружена. Анализ этой записи не запускался.')
                    continue

                state = str(job.get('status', '')).upper()
                if self._is_failed_state(state):
                    self._add_ai_message(localize_backend_message(job.get('errorMessage')) or 'Не удалось завершить анализ этой записи.')
                    continue

                if self._is_completed_state(state):
                    self._add_ai_message('Анализ завершен, но отчет пока недоступен.')
                    continue

                if str(job.get('jobId') or '') == active_job_id:
                    self._job_id = active_job_id
                    self._start_processing()
                else:
                    self._add_ai_message('Анализ этой записи все еще выполняется.')

            if active_job_id:
                self._start_polling()
                self._apply_open_scroll_position()
                return

            if pending_upload_id:
                self._apply_open_scroll_position()
                return

            self._set_state('idle')
            self._add_upload_zone()
            self._apply_open_scroll_position()
        finally:
            if not self._pending_open_scroll_to_bottom and self._pending_open_scroll_widget is None:
                self.setUpdatesEnabled(True)
                self.update()

    def _restore_backend_session_failed(self, message: str):
        if self._state in ('uploading', 'processing'):
            return
        self._show_empty_state()
        show_toast(self, localize_backend_message(message), 'error')

    def _render_uploaded_bubble(self, upload: dict, scroll=True):
        filename = upload.get('originalFilename') or upload.get('filename') or 'аудиофайл'
        size_str = self._fmt_size(int(upload.get('sizeBytes') or 0))
        self._add_upload_message(filename, size_str, scroll=scroll)

    def _build_attempts(self, uploads: list, jobs: list, reports: list) -> list[dict]:
        jobs_by_upload = defaultdict(list)
        for job in jobs:
            jobs_by_upload[str(job.get('uploadId') or '')].append(job)

        reports_by_job = {
            str(report.get('jobId') or ''): report
            for report in reports
        }

        attempts = []
        for upload in sorted(uploads, key=lambda item: str(item.get('createdAt') or '')):
            upload_id = str(upload.get('uploadId') or '')
            upload_jobs = sorted(jobs_by_upload.get(upload_id, []), key=lambda item: str(item.get('createdAt') or ''))
            latest_job = upload_jobs[-1] if upload_jobs else {}
            report = reports_by_job.get(str(latest_job.get('jobId') or ''), {})
            attempts.append({
                'upload': upload,
                'job': latest_job,
                'report': report,
            })
        return attempts

    @staticmethod
    def _find_latest_active_job_id(attempts: list[dict]) -> str:
        for attempt in reversed(attempts):
            job = attempt.get('job') or {}
            report = attempt.get('report') or {}
            state = str(job.get('status', '')).upper()
            if job and not report and state and state not in ('DONE', 'COMPLETED', 'SUCCESS', 'FAILED', 'ERROR'):
                return str(job.get('jobId') or '')
        return ''

    @staticmethod
    def _is_completed_state(state: str) -> bool:
        return state in ('DONE', 'COMPLETED', 'SUCCESS')

    @staticmethod
    def _is_failed_state(state: str) -> bool:
        return state in ('FAILED', 'ERROR')

    # ── State management ───────────────────────────────────────────
    def _reset_all(self):
        self._queue_wait_timer.stop()
        if self._poll_timer is not None:
            self._poll_timer.stop()
            self._poll_timer = None
        if hasattr(self, '_spin_timer') and self._spin_timer is not None:
            self._spin_timer.stop()
        if hasattr(self, '_prog_timer') and self._prog_timer is not None:
            self._prog_timer.stop()
        self._clear_inner_layout()
        self._set_state('idle')
        self._progress = 0
        self._job_id = None
        self._upload_id = None
        self._report_id = None
        self._polling = False
        self._poll_worker = None
        self._current_pdf_path = None
        self._proc_card = None
        self._prog_card = None
        self._prog_bar = None
        self._prog_lbl = None
        self._upload_zone = None
        self._has_attempts = False
        self._session = {}
        self._settings_prompt_widget = None
        self._settings_prompt_signature = None
        self._set_settings_busy(False)
        self._pending_open_scroll_widget = None
        self._pending_open_scroll_to_bottom = False
        self._cancel_pending_scroll()

    def _cancel_pending_scroll(self):
        self._scroll_request_id += 1

    def _run_requested_scroll(self, request_id: int, callback):
        if request_id != self._scroll_request_id:
            return
        callback()

    def _request_scroll(self, callback):
        self._scroll_request_id += 1
        request_id = self._scroll_request_id
        QTimer.singleShot(
            0,
            lambda request_id=request_id, callback=callback: self._run_requested_scroll(request_id, callback)
        )

    def _scroll_to_bottom(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _request_scroll_to_bottom(self):
        self._request_scroll(self._scroll_to_bottom)

    def _scroll_to_widget_top(self, widget, margin=16):
        if widget is None:
            return
        bar = self.scroll.verticalScrollBar()
        target_y = widget.mapTo(self.chat_widget, QPoint(0, 0)).y()
        bar.setValue(max(0, target_y - margin))

    def _request_scroll_to_widget_top(self, widget):
        if widget is None:
            return
        self._request_scroll(lambda widget=widget: self._scroll_to_widget_top(widget))

    def _open_scroll_waits_for_range(self) -> bool:
        content_height = max(self.chat_widget.sizeHint().height(), self.inner.sizeHint().height())
        viewport_height = self.scroll.viewport().height()
        return content_height > viewport_height and self.scroll.verticalScrollBar().maximum() <= 0

    def _apply_open_scroll_position(self, widget=None):
        self.chat_layout.activate()
        self.inner_lay.activate()
        self.chat_widget.adjustSize()
        self.inner.adjustSize()
        self._pending_open_scroll_widget = widget
        self._pending_open_scroll_to_bottom = widget is None
        if not self.isVisible():
            return
        if widget is None and self._open_scroll_waits_for_range():
            return
        self._pending_open_scroll_widget = None
        self._pending_open_scroll_to_bottom = False
        if widget is not None:
            self._scroll_to_widget_top(widget)
        else:
            self._scroll_to_bottom()
        if not self.updatesEnabled():
            self.setUpdatesEnabled(True)
            self.update()

    def _add_to_chat(self, widget):
        self.inner_lay.addWidget(widget)
        self._request_scroll_to_bottom()

    # ── Empty state ────────────────────────────────────────────────
    def _show_empty_state(self):
        self._clear_inner_layout()
        self._has_attempts = False
        wrapper = QWidget()
        wrapper.setStyleSheet('background: transparent;')
        w_lay = QVBoxLayout(wrapper)
        w_lay.setSpacing(10)
        w_lay.setAlignment(Qt.AlignCenter)

        icon_lbl = QLabel('✦')
        icon_lbl.setAlignment(Qt.AlignCenter)
        icon_lbl.setFixedSize(64, 64)
        icon_lbl.setStyleSheet(f"""
            background: {C['indigo_100']};
            border-radius: 16px;
            font-size: 30px;
            color: {C['indigo_600']};
            border: none;
        """)
        w_lay.addWidget(icon_lbl, 0, Qt.AlignCenter)
        w_lay.addWidget(make_label('Все готово к анализу выступления', size=20,
                                   weight=QFont.DemiBold, color=C['slate_900'],
                                   align=Qt.AlignHCenter))
        w_lay.addWidget(make_label(
            'Загрузите аудиозапись, чтобы получить подробную обратную связь от ИИ',
            size=14, color=C['slate_600'], align=Qt.AlignHCenter, wrap=True
        ))
        self._add_to_chat(wrapper)
        self._add_upload_zone()

    # ── File upload simulation ─────────────────────────────────────
    def _on_file_selected(self, path: str):
        if self._state != 'idle':
            return

        ext = os.path.splitext(path)[1].lower()
        if ext not in ALLOWED_AUDIO_EXTENSIONS:
            show_toast(self, 'Выберите аудио или видео выступления', 'error')
            return

        size = os.path.getsize(path)
        if size > MAX_UPLOAD_SIZE_BYTES:
            show_toast(self, f'Размер файла должен быть меньше {MAX_UPLOAD_SIZE_MB} МБ', 'error')
            return

        if not self._session_id:
            show_toast(self, 'Сначала создайте сессию на сервере, затем загружайте аудио', 'error')
            return

        self._set_state('uploading')
        self._job_id = None
        self._upload_id = None
        session_id = self._session_id
        filename = os.path.basename(path)
        size_str = self._fmt_size(size)

        if self._has_attempts or self._settings_prompt_widget is not None:
            self._remove_upload_zone()
            self._remove_settings_prompt()
        else:
            self._clear_inner_layout()

        # User bubble
        self._add_upload_message(filename, size_str)

        # Upload progress card
        self._prog_card = self._make_progress_card(filename, size_str)
        self.inner_lay.addWidget(self._prog_card)
        self.inner_lay.addStretch()

        self._set_upload_progress(10, 'Загрузка на сервер...')
        self._start_session_worker(
            session_id,
            lambda: api.upload_audio(session_id, path),
            self._upload_done,
        )

    def _make_progress_card(self, filename, size_str):
        card = Card(radius=16)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(16)

        icon_box = QLabel('🎵')
        icon_box.setFixedSize(48, 48)
        icon_box.setAlignment(Qt.AlignCenter)
        icon_box.setStyleSheet(f"""
            background: {C['indigo_100']};
            border-radius: 12px;
            font-size: 22px;
            border: none;
        """)
        lay.addWidget(icon_box, 0, Qt.AlignTop)

        right = QVBoxLayout()
        right.setSpacing(8)
        name_lbl = make_label(filename, size=14, weight=QFont.DemiBold, color=C['slate_900'])
        size_lbl = make_label(size_str, size=13, color=C['slate_500'])
        right.addWidget(name_lbl)
        right.addWidget(size_lbl)

        self._prog_bar = QProgressBar()
        self._prog_bar.setRange(0, 100)
        self._prog_bar.setValue(0)
        self._prog_bar.setFixedHeight(8)
        self._prog_bar.setStyleSheet(PROGRESS_STYLE)
        right.addWidget(self._prog_bar)

        self._prog_lbl = make_label('Загрузка... 0%', size=13, color=C['slate_600'])
        right.addWidget(self._prog_lbl)

        lay.addLayout(right, 1)
        return card

    def _set_upload_progress(self, value: int, message: str):
        self._prog_val = value
        if getattr(self, '_prog_bar', None) is not None:
            self._prog_bar.setValue(value)
        if getattr(self, '_prog_lbl', None) is not None:
            self._prog_lbl.setText(f'{message} {value}%')

    def _tick_upload(self):
        self._prog_val += 10
        self._prog_bar.setValue(self._prog_val)
        self._prog_lbl.setText(f'Загрузка... {self._prog_val}%')
        if self._prog_val >= 100:
            self._prog_timer.stop()
            QTimer.singleShot(200, self._start_processing)

    def _upload_done(self, upload: dict):
        self._set_upload_progress(45, 'Файл загружен. Запускаем анализ...')
        upload_id = upload.get('uploadId')
        if not upload_id:
            self._pipeline_failed('Сервер не вернул uploadId.')
            return
        self._upload_id = str(upload_id)
        self._create_saved_audio_job()

    def _create_saved_audio_job(self):
        if not self._upload_id or not self._session_id:
            return
        self._start_processing()
        self._proc_title.setText('Проверяем готовность анализа...')
        upload_id = self._upload_id
        session_id = self._session_id
        self._start_session_worker(
            session_id,
            lambda: api.create_job(session_id, upload_id),
            self._job_created,
            self._job_start_failed,
        )

    def _job_start_failed(self, message: str):
        self._show_waiting_status('Анализ сейчас недоступен', localize_backend_message(message))

    def _job_created(self, job: dict):
        self._job_id = str(job.get('jobId', ''))
        if not self._job_id:
            self._pipeline_failed('Сервер не вернул jobId.')
            return
        self._set_upload_progress(70, 'Задача анализа создана...')
        self._start_processing()
        self._job_status_loaded(job)
        self._start_polling()

    # ── Processing ─────────────────────────────────────────────────
    def _start_processing(self):
        self._set_state('processing')
        if getattr(self, '_proc_card', None) is not None:
            self._update_processing_status('PROCESSING', 'Проверяем состояние анализа...')
            return
        # Remove progress card
        if hasattr(self, '_prog_card') and self._prog_card is not None:
            self._prog_card.deleteLater()
            self._prog_card = None
            self._prog_bar = None
            self._prog_lbl = None
        self._remove_trailing_spacers()

        # AI typing bubble
        ai_row = QHBoxLayout()
        ai_icon = QLabel('✦')
        ai_icon.setFixedSize(32, 32)
        ai_icon.setAlignment(Qt.AlignCenter)
        ai_icon.setStyleSheet(f"""
            background: {C['indigo_100']};
            border-radius: 8px;
            font-size: 15px;
            color: {C['indigo_600']};
            border: none;
        """)
        ai_row.addWidget(ai_icon, 0, Qt.AlignTop)
        ai_row.addWidget(ChatBubbleAI(
            'Запись сохранена. Проверяем состояние задачи анализа.'
        ))
        ai_row.addStretch()
        ai_w = QWidget()
        ai_w.setStyleSheet('background: transparent;')
        ai_w.setLayout(ai_row)
        self.inner_lay.addWidget(ai_w)

        # Processing card
        proc_card = QFrame()
        proc_card.setObjectName('ProcCard')
        proc_card.setStyleSheet(f"""
            QFrame#ProcCard {{
                background: {C['white']};
                border: 1px solid {C['indigo_200']};
                border-radius: 16px;
            }}
        """)
        pc_lay = QVBoxLayout(proc_card)
        pc_lay.setContentsMargins(32, 32, 32, 32)
        pc_lay.setSpacing(12)
        pc_lay.setAlignment(Qt.AlignVCenter)

        spin_lbl = QLabel('◌')
        spin_lbl.setFixedHeight(48)
        spin_lbl.setAlignment(Qt.AlignCenter)
        spin_lbl.setStyleSheet(
            f'font-size: 40px; color: {C["indigo_600"]}; background: transparent; border: none;'
        )
        pc_lay.addWidget(spin_lbl, 0, Qt.AlignCenter)
        self._proc_title = make_label('Проверяем состояние анализа...', size=17,
                                    weight=QFont.DemiBold, color=C['slate_900'],
                                    align=Qt.AlignHCenter, wrap=True)
        pc_lay.addWidget(self._proc_title)
        self._proc_detail = make_label(
            'Запись сохранена на сервере.',
            size=14, color=C['slate_600'], wrap=True, align=Qt.AlignHCenter
        )
        self._proc_detail.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        pc_lay.addWidget(self._proc_detail)
        self._proc_retry_button = QPushButton('Проверить статус')
        self._proc_retry_button.setIcon(self.style().standardIcon(QStyle.SP_BrowserReload))
        self._proc_retry_button.setStyleSheet(BTN_OUTLINE_SM)
        self._proc_retry_button.setCursor(Qt.PointingHandCursor)
        self._proc_retry_button.clicked.connect(self._resume_waiting_job)
        self._proc_retry_button.hide()
        pc_lay.addWidget(self._proc_retry_button, 0, Qt.AlignHCenter)
        self.inner_lay.addWidget(proc_card)
        self.inner_lay.addStretch()
        self._proc_card = proc_card

        # Animate spinner
        self._spin_chars = ['◌', '○', '◎', '●', '◎', '○']
        self._spin_idx = 0
        self._spin_lbl = spin_lbl
        self._spin_timer = QTimer(self)
        self._spin_timer.timeout.connect(self._tick_spin)
        self._spin_timer.start(200)

    def _tick_spin(self):
        self._spin_lbl.setText(self._spin_chars[self._spin_idx % len(self._spin_chars)])
        self._spin_idx += 1

    def _update_processing_status(self, state: str, stage: str):
        if getattr(self, '_proc_card', None) is None:
            return
        self._proc_title.setText(stage)
        self._proc_retry_button.hide()
        if state in ('QUEUED', 'PENDING', 'CREATED'):
            self._spin_timer.stop()
            self._spin_lbl.setPixmap(self.style().standardIcon(QStyle.SP_MessageBoxInformation).pixmap(32, 32))
            self._proc_detail.setText('Запись сохранена. Задача ожидает запуска обработчика.')
            if not self._queue_wait_timer.isActive():
                self._queue_wait_timer.start()
        else:
            self._queue_wait_timer.stop()
            if not self._spin_timer.isActive():
                self._spin_lbl.clear()
                self._spin_timer.start(200)
            self._proc_detail.setText('Обработка записи выполняется на сервере.')

    def _queue_wait_timed_out(self):
        self._queue_wait_timer.stop()
        if self._state != 'processing' or getattr(self, '_proc_card', None) is None:
            return
        self._show_waiting_status('Обработка пока не началась',
            'Запись сохранена, задача остается в очереди. '
            'Сервер еще не начал обработку. Можно вернуться к записи позже.')

    def _show_waiting_status(self, title: str, message: str):
        self._queue_wait_timer.stop()
        if getattr(self, '_proc_card', None) is None:
            return
        if self._poll_timer is not None:
            self._poll_timer.stop()
        self._spin_timer.stop()
        self._spin_lbl.setPixmap(self.style().standardIcon(QStyle.SP_MessageBoxInformation).pixmap(32, 32))
        self._set_state('waiting')
        self._proc_title.setText(title)
        self._proc_detail.setText(message or 'Запись сохранена. Повторите запуск анализа позже.')
        self._proc_retry_button.setText('Проверить статус' if self._job_id else 'Повторить запуск')
        self._proc_retry_button.show()

    def _resume_waiting_job(self):
        if self._state != 'waiting':
            return
        if not self._job_id:
            self._create_saved_audio_job()
            return
        self._set_state('processing')
        self._update_processing_status('QUEUED', localize_job_stage('QUEUED'))
        self._start_polling()

    def _start_polling(self):
        if self._poll_timer is None:
            self._poll_timer = QTimer(self)
            self._poll_timer.timeout.connect(self._poll_job)
        self._poll_timer.start(2000)
        self._poll_job()

    def _poll_job(self):
        if self._polling or not self._job_id:
            return
        self._polling = True
        session_id = self._session_id
        job_id = self._job_id
        view_token = self._view_token
        worker = ApiWorker(lambda: api.get_job(job_id), self)

        def is_current():
            return (session_id == self._session_id and job_id == self._job_id
                    and view_token == self._view_token and self._state == 'processing')

        worker.succeeded.connect(lambda status: self._job_status_loaded(status) if is_current() else None)
        worker.failed.connect(lambda message: self._pipeline_failed(message) if is_current() else None)
        worker.finished.connect(lambda: self._poll_finished(worker))
        self._poll_worker = worker
        self._workers.append(worker)
        worker.start()

    def _poll_finished(self, worker):
        if worker is self._poll_worker:
            self._polling = False
            self._poll_worker = None
        self._forget_worker(worker)

    def _job_status_loaded(self, status: dict):
        if self._state != 'processing':
            return
        progress = status.get('progress')
        if progress is not None and getattr(self, '_prog_bar', None) is not None:
            self._prog_bar.setValue(max(0, min(int(progress), 100)))

        state = str(status.get('status', '')).upper()
        stage = localize_job_stage(status.get('currentStage') or state or 'PROCESSING')
        if getattr(self, '_prog_lbl', None) is not None:
            self._prog_lbl.setText(stage)

        if state in ('FAILED', 'ERROR'):
            self._pipeline_failed(localize_backend_message(status.get('errorMessage')) or 'Анализ завершился с ошибкой.')
            return

        if state in ('QUEUED', 'PENDING', 'CREATED') and status.get('processingAvailable') is False:
            self._show_waiting_status('Анализ сейчас недоступен', status.get('waitingMessage'))
            return

        self._update_processing_status(state, stage)

        report_id = status.get('reportId')
        if self._is_completed_state(state) and report_id:
            self._queue_wait_timer.stop()
            if self._poll_timer is not None:
                self._poll_timer.stop()
            self._report_id = str(report_id)
            self._start_session_worker(
                self._session_id,
                lambda: api.get_report(self._report_id),
                self._report_loaded,
            )

    def _report_loaded(self, report: dict):
        if not report or not (report.get('modelOutput') or report.get('defenseAnalysis') or report.get('strengths')
                              or (report.get('nextVersion') or {}).get('fullText')):
            self._pipeline_failed('Сервер вернул пустой отчёт. Обновите сервис текстового анализа и повторите обработку записи.')
            return
        self._report_id = str(report.get('reportId') or self._report_id or '')
        self._complete_analysis(self._map_report(report), report_id=self._report_id)

    # ── Analysis complete ──────────────────────────────────────────
    def _complete_analysis(self, report_data=None, show_success_toast=True, report_id=None):
        self._queue_wait_timer.stop()
        if hasattr(self, '_spin_timer') and self._spin_timer is not None:
            self._spin_timer.stop()
        self._set_state('success')
        if hasattr(self, '_proc_card') and self._proc_card is not None:
            self._proc_card.deleteLater()
            self._proc_card = None

        self._remove_trailing_spacers()
        resolved_report_id = str(report_id or self._report_id or '')
        self._report_id = resolved_report_id or self._report_id
        self._add_ai_message('Анализ завершен. Ниже ваш подробный отчет с обратной связью.')
        report_widget = self._add_report_widget(report_data or self._build_report_payload(score=0), resolved_report_id)
        self._set_state('idle')
        self._add_upload_zone()

        if show_success_toast:
            show_toast(self, 'Анализ завершен!', 'success')

        self._request_scroll_to_widget_top(report_widget)
        return

        # AI complete message
        ai_row = QHBoxLayout()
        ai_icon = QLabel('✦')
        ai_icon.setFixedSize(32, 32)
        ai_icon.setAlignment(Qt.AlignCenter)
        ai_icon.setStyleSheet(f"""
            background: {C['indigo_100']};
            border-radius: 8px;
            font-size: 15px;
            color: {C['indigo_600']};
            border: none;
        """)
        ai_row.addWidget(ai_icon, 0, Qt.AlignTop)
        ai_row.addWidget(ChatBubbleAI('Анализ завершен. Ниже ваш подробный отчет с обратной связью.'))
        ai_row.addStretch()
        ai_w = QWidget()
        ai_w.setStyleSheet('background: transparent;')
        ai_w.setLayout(ai_row)
        self.inner_lay.addWidget(ai_w)

        # Report widget
        report = PitchReportWidget(report_data or self._build_report_payload(score=0), self._on_download_pdf)
        self.inner_lay.addWidget(report, 0, Qt.AlignTop)
        self.inner_lay.addStretch()

        if show_success_toast:
            show_toast(self, 'Анализ завершен!', 'success')

        QTimer.singleShot(100, lambda: self.scroll.verticalScrollBar().setValue(
            self.scroll.verticalScrollBar().maximum()
        ))

    # ── Existing rehearsal ─────────────────────────────────────────
    def _load_existing(self, rehearsal: dict):
        self._show_empty_state()

    # ── Helpers ────────────────────────────────────────────────────
    @staticmethod
    def _fmt_size(b):
        if b < 1024:
            return f'{b} B'
        if b < 1024 ** 2:
            return f'{b/1024:.1f} KB'
        return f'{b/1024**2:.1f} MB'

    def _map_report(self, report: dict) -> dict:
        analysis_meta = report.get('analysisMeta') or {}
        return self._build_report_payload(
            score=self._score(report.get('overallScore')),
            strengths=report.get('strengths') or [],
            blockers=report.get('improvements') or [],
            recommendations=report.get('recommendations') or [],
            current_length=self._report_duration_label(report),
            next_version_changes=report.get('nextVersionChanges') or [],
            next_version=report.get('nextVersion') or {},
            recommendations_summary=report.get('recommendationsSummary') or [],
            recommendation_details=report.get('recommendationDetails') or [],
            analysis_meta=analysis_meta,
            voice_analysis=report.get('voiceAnalysis') or {},
            terminology=report.get('terminology') or {},
            defense_analysis=report.get('defenseAnalysis') or {},
            model_output=report.get('modelOutput'),
        )

    def _build_report_payload(
        self,
        *,
        score: int,
        strengths: list[str] | None = None,
        blockers: list[str] | None = None,
        recommendations: list[str] | None = None,
        current_length: str = '',
        next_version_changes: list[str] | None = None,
        next_version: dict | None = None,
        recommendations_summary: list[str] | None = None,
        recommendation_details: list[dict] | None = None,
        analysis_meta: dict | None = None,
        voice_analysis: dict | None = None,
        terminology: dict | None = None,
        defense_analysis: dict | None = None,
        model_output=None,
    ) -> dict:
        strengths = [str(item).strip() for item in (strengths or []) if str(item).strip()]
        blockers = [str(item).strip() for item in (blockers or []) if str(item).strip()]
        recommendations = [str(item).strip() for item in (recommendations or []) if str(item).strip()]
        next_version_changes = [str(item).strip() for item in (next_version_changes or []) if str(item).strip()]
        recommendations_summary = [str(item).strip() for item in (recommendations_summary or []) if str(item).strip()]

        report_data = {
            'reportTitle': 'Разбор научного доклада',
            'reportSubtitle': '\u0427\u0442\u043e \u0438\u0441\u043f\u0440\u0430\u0432\u0438\u0442\u044c \u043f\u0435\u0440\u0435\u0434 \u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0438\u043c \u0432\u044b\u0441\u0442\u0443\u043f\u043b\u0435\u043d\u0438\u0435\u043c',
            'context': {},
            'strengths': strengths,
            'blockers': blockers,
            'nextVersionChanges': next_version_changes,
            'nextVersion': self._map_next_version(next_version),
            'recommendationsSummary': recommendations_summary or recommendations,
            'recommendations': self._map_recommendation_details(recommendation_details),
            'voiceAnalysis': voice_analysis or {},
            'terminology': terminology or {},
            'defenseAnalysis': defense_analysis or {},
            'modelOutput': model_output,
        }
        context = dict(report_data.get('context') or {})
        session = self._session or self._config.get('session') or {}
        analysis_meta = analysis_meta or {}

        duration_target_seconds = self._as_int(session.get('durationTargetSeconds')) or self._as_int(analysis_meta.get('targetDurationSec'))
        if duration_target_seconds:
            context['timeLimit'] = format_duration_text(duration_target_seconds)

        if current_length:
            context['currentLength'] = current_length

        report_data['context'] = context
        return report_data

    @staticmethod
    def _report_duration_label(report: dict) -> str:
        for key in ('durationSeconds', 'audioDurationSeconds', 'transcriptDurationSeconds', 'durationSec'):
            try:
                seconds = int(report.get(key) or 0)
            except (TypeError, ValueError):
                seconds = 0
            if seconds > 0:
                minutes, remainder = divmod(seconds, 60)
                return f'~{minutes}:{remainder:02d}'
        analysis_meta = report.get('analysisMeta') or {}
        actual_duration = str(analysis_meta.get('actualDuration') or '').strip()
        if actual_duration:
            try:
                seconds = round(float(actual_duration))
                return f'~{seconds // 60}:{seconds % 60:02d}'
            except ValueError:
                pass
            return f'~{actual_duration}'
        return ''

    @staticmethod
    def _map_next_version(next_version: dict | None) -> dict:
        next_version = next_version or {}
        blocks = []
        for index, block in enumerate(next_version.get('blocks') or []):
            if not isinstance(block, dict):
                continue
            title = str(block.get('title') or block.get('label') or '').strip()
            content = str(block.get('content') or block.get('text') or '').strip()
            if title and content:
                blocks.append({
                    'id': f'next-version-{index + 1}',
                    'title': title,
                    'content': content,
                })
        return {
            'title': str(next_version.get('title') or '').strip(),
            'fullText': str(next_version.get('fullText') or next_version.get('full_text') or '').strip(),
            'blocks': blocks,
            'note': str(next_version.get('note') or '').strip(),
        }

    @staticmethod
    def _map_recommendation_details(recommendation_details: list[dict] | None) -> list[dict]:
        cards = []
        for index, change in enumerate(recommendation_details or []):
            if not isinstance(change, dict):
                continue
            audience_effect = change.get('audienceEffect') or {}
            if not isinstance(audience_effect, dict):
                audience_effect = {}
            cards.append({
                'id': f'real-{index + 1}',
                'section': str(change.get('title') or '').strip(),
                'before': str(change.get('before') or '').strip(),
                'after': str(change.get('after') or '').strip(),
                'whyOldWasWeaker': str(change.get('whyBeforeWeaker') or '').strip(),
                'whyNewIsBetter': str(change.get('whyAfterBetter') or '').strip(),
                'whatAudienceUnderstands': str(audience_effect.get('understandsBetter') or '').strip(),
                'whatAudienceFeels': str(audience_effect.get('feelsMore') or '').strip(),
            })
        return cards

    @staticmethod
    def _as_int(value) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _score(value) -> int:
        try:
            return max(0, min(int(value), 100))
        except (TypeError, ValueError):
            return 0

    def _pipeline_failed(self, message: str):
        self._queue_wait_timer.stop()
        message = localize_backend_message(message)
        self._set_state('error')
        self._polling = False
        if self._poll_timer is not None:
            self._poll_timer.stop()
        if hasattr(self, '_spin_timer') and self._spin_timer is not None:
            self._spin_timer.stop()
        if getattr(self, '_proc_card', None) is not None:
            self._proc_card.deleteLater()
            self._proc_card = None
        if getattr(self, '_prog_card', None) is not None:
            self._prog_card.deleteLater()
            self._prog_card = None
            self._prog_bar = None
            self._prog_lbl = None
        self._remove_upload_zone()
        self._remove_trailing_spacers()
        self._add_ai_message(message)
        self._set_state('idle')
        if self._session_id:
            self._add_upload_zone()
            if not self._has_attempts:
                self._ensure_settings_prompt_visible()
        show_toast(self, message, 'error')

    def _forget_worker(self, worker):
        if worker in self._workers:
            self._workers.remove(worker)

    def _on_download_pdf(self, report_id=None):
        resolved_report_id = str(report_id or self._report_id or '')
        if not resolved_report_id:
            show_toast(self, 'PDF-отчет для этого элемента недоступен.', 'error')
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            'Сохранить PDF-отчет',
            f'speechthesis-report-{resolved_report_id}.pdf',
            'PDF-файлы (*.pdf);;Все файлы (*)',
        )
        if not path:
            return

        self._current_pdf_path = path
        worker = ApiWorker(lambda: api.download_pdf(resolved_report_id), self)
        worker.succeeded.connect(self._pdf_downloaded)
        worker.failed.connect(lambda message: show_toast(self, localize_backend_message(message), 'error'))
        worker.finished.connect(lambda: self._forget_worker(worker))
        self._workers.append(worker)
        worker.start()

    def _pdf_downloaded(self, content: bytes):
        with open(self._current_pdf_path, 'wb') as pdf_file:
            pdf_file.write(content)
        show_toast(self, 'PDF-отчет успешно скачан', 'success')

