"""Time series from the voice service, with no generated or sample measurements."""
import math

from PyQt5.QtCore import Qt, QLineF, QRectF
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QWidget, QSizePolicy

from styles import C


def number(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def metric_points(metric):
    points = []
    for point in metric.get('series') or []:
        if not isinstance(point, dict):
            continue
        time = number(point.get('timeSec', point.get('time_sec')))
        value = number(point.get('value'))
        if time is not None and value is not None:
            points.append((time, value, point))
    return sorted(points, key=lambda item: item[0])


def format_value(value, unit):
    value = number(value)
    if value is None:
        return ''
    if unit == 'score':
        return f'{value * 100:.0f}%'
    if unit == 'wpm':
        return f'{value:.0f} сл/мин'
    if unit == 'sec':
        return f'{value:.2f} с'
    return f'{value:.2f}'


def format_time(value):
    minutes, seconds = divmod(max(0, value), 60)
    return f'{int(minutes)}:{seconds:04.1f}'


class VoiceMetricChart(QWidget):
    def __init__(self, metric, parent=None):
        super().__init__(parent)
        self.metric = metric
        self.points = metric_points(metric)
        self.setFixedHeight(210)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)

    def _plot(self):
        left = 74
        if self.points:
            _, _, low, high = self._limits()
            labels = [format_value(value, self.metric.get('unit')) for value in (low, (low + high) / 2, high)]
            left = max(left, max(self.fontMetrics().horizontalAdvance(text) for text in labels) + 12)
        return QRectF(left, 16, max(20, self.width() - left - 20), self.height() - 56)

    def _limits(self):
        times = [point[0] for point in self.points]
        values = [point[1] for point in self.points]
        threshold = number(self.metric.get('optimalThreshold', self.metric.get('optimal_threshold')))
        if threshold is not None:
            values.append(threshold)
        if self.metric.get('unit') == 'score':
            low, high = min(0.0, min(values)), max(1.0, max(values))
        else:
            low, high = min(0.0, min(values)), max(values)
            high += max((high - low) * 0.12, 0.1)
        return 0.0, max(max(times), 1.0), low, high

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.points:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        chart = self._plot()
        x_min, x_max, y_min, y_max = self._limits()
        unit = self.metric.get('unit')

        def xy(time, value):
            return (chart.left() + (time - x_min) / (x_max - x_min) * chart.width(),
                    chart.bottom() - (value - y_min) / (y_max - y_min) * chart.height())

        for fraction in (0.0, 0.5, 1.0):
            value = y_min + fraction * (y_max - y_min)
            y = xy(0, value)[1]
            painter.setPen(QPen(QColor(C['slate_200']), 1))
            painter.drawLine(QLineF(chart.left(), y, chart.right(), y))
            painter.setPen(QColor(C['slate_500']))
            painter.drawText(QRectF(0, y - 10, chart.left() - 8, 20), Qt.AlignRight | Qt.AlignVCenter, format_value(value, unit))
            time = x_min + fraction * (x_max - x_min)
            x = xy(time, y_min)[0]
            painter.drawText(QRectF(x - 30, chart.bottom() + 8, 60, 22), Qt.AlignCenter, format_time(time))

        threshold = number(self.metric.get('optimalThreshold', self.metric.get('optimal_threshold')))
        if threshold is not None:
            y = xy(0, threshold)[1]
            painter.setPen(QPen(QColor(C['amber_600']), 1, Qt.DashLine))
            painter.drawLine(QLineF(chart.left(), y, chart.right(), y))

        path = QPainterPath()
        path.moveTo(*xy(*self.points[0][:2]))
        for time, value, _ in self.points[1:]:
            path.lineTo(*xy(time, value))
        painter.setPen(QPen(QColor(C['indigo_600']), 2))
        painter.drawPath(path)
        colors = {'good': 'green_600', 'excellent': 'green_600', 'ok': 'blue_600', 'weak': 'amber_600', 'poor': 'red_600'}
        for time, value, source in self.points:
            x, y = xy(time, value)
            painter.setBrush(QColor(C[colors.get(source.get('band'), 'indigo_600')]))
            painter.setPen(QPen(QColor(C['white']), 1))
            painter.drawEllipse(QRectF(x - 3.5, y - 3.5, 7, 7))
        painter.end()

    def mouseMoveEvent(self, event):
        if self.points:
            chart = self._plot()
            x_min, x_max, _, _ = self._limits()
            time = x_min + (event.pos().x() - chart.left()) / chart.width() * (x_max - x_min)
            point = min(self.points, key=lambda item: abs(item[0] - time))
            self.setToolTip(f'{format_time(point[0])} · {format_value(point[1], self.metric.get("unit"))}')
        super().mouseMoveEvent(event)
