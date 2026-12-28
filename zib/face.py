"""Zib's body: a small white alien drawn on a see-through window."""
import math
import random
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QLineEdit, QWidget

WIDTH, HEIGHT = 320, 430
BUBBLE = QRectF(10, 8, 300, 132)
CENTER = QPointF(160, 262)
INK = QColor("#17171c")
BUBBLE_SECONDS = 6.0
FRAME_MS = 33
STATUS = {"waking": "waking up...", "thinking": "thinking...", "nap": "napping", "deaf": "mic off", "idle": ""}

IDLE_BEFORE_WANDER = 25.0      # left alone this long, he starts roaming the desktop
WANDER_EVERY = (10.0, 26.0)    # random seconds between picking a new spot to amble to
WANDER_STEP = 2.0              # px per frame while wandering off (slow amble)
RETURN_STEP = 7.0             # px per frame heading home when you come back (quicker, attentive)


def step_toward(current: tuple[float, float], target: tuple[float, float], max_step: float) -> tuple[float, float]:
    """Move from current toward target by at most max_step pixels; snap on arrival."""
    dx, dy = target[0] - current[0], target[1] - current[1]
    distance = math.hypot(dx, dy)
    if distance <= max_step or distance == 0:
        return (float(target[0]), float(target[1]))
    return (current[0] + dx / distance * max_step, current[1] + dy / distance * max_step)


def clamp_spot(x: float, y: float, left: float, top: float, right: float, bottom: float) -> tuple[float, float]:
    return (min(max(x, left), right), min(max(y, top), bottom))


def wander_spot(bounds: tuple[float, float, float, float], rng) -> tuple[float, float]:
    """A random resting spot somewhere on the screen, within the window-safe bounds."""
    left, top, right, bottom = bounds
    return (rng.uniform(left, right), rng.uniform(top, bottom))


class Face(QWidget):
    typed = Signal(str)
    poked = Signal()
    menu_requested = Signal(object)

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(WIDTH, HEIGHT)
        self.setWindowTitle("Zib")
        self.state, self.is_deaf = "waking", False
        self._mood = self._shown_mood = self._level = self._mouth = 0.0
        self._hearing = 0.0
        self.job = ""
        self.sees = False  # the camera switch, shown so sight is never a surprise
        self.watches = False  # the screen-sight switch, shown for the same reason
        self._text, self._text_until = "", 0.0
        self._blink_at = time.monotonic() + 2
        self._press = None
        self._home: QPoint | None = None   # where he lives / returns to (updated when you drag him)
        self._target: QPoint | None = None
        self._fx = self._fy = 0.0          # his float position, so slow drift doesn't round away
        self._active_at = time.monotonic()
        self._next_wander = self._active_at + IDLE_BEFORE_WANDER
        self._perk = 0.0                   # a little hop when he notices you're back
        self._input = QLineEdit(self)
        self._input.setGeometry(30, HEIGHT - 36, WIDTH - 60, 30)
        self._input.setPlaceholderText("Type to Zib, Enter to send")
        self._input.setMaxLength(500)
        self._input.setStyleSheet(
            "QLineEdit{background:#fffdf7;color:#17171c;border:2px solid #17171c;border-radius:12px;padding:2px 10px;}"
            "QLineEdit:focus{border-color:#e4572e;}")
        self._input.returnPressed.connect(self._send)
        self._input.hide()
        self._timer = QTimer(self, interval=FRAME_MS, timeout=self._tick)
        self._timer.start()

    def say(self, text: str) -> None:
        self._text, self._text_until = text, time.monotonic() + BUBBLE_SECONDS
        self._woke()

    def set_level(self, level: float) -> None:
        self._level = level

    def set_hearing(self, peak: float) -> None:
        """Light the antenna when the microphone picks something up."""
        self._hearing = max(self._hearing, min(1.0, peak / 0.01))

    def set_mood(self, mood: float) -> None:
        self._mood = mood

    def set_state(self, state: str) -> None:
        self.state = state
        if state != "idle":
            self._woke()  # he's doing something, so stop wandering and come home

    def _woke(self, now: float | None = None) -> None:
        """Called whenever he's used or speaking: head home, and hop if he'd wandered off."""
        now = now if now is not None else time.monotonic()
        if now - self._active_at > IDLE_BEFORE_WANDER:
            self._perk = 1.0
        self._active_at = now
        if self._home is not None:
            self._target = self._home

    def _roam_bounds(self) -> tuple[float, float, float, float]:
        area = self.screen().availableGeometry()
        return (area.left(), area.top(), area.right() - WIDTH, area.bottom() - HEIGHT)

    def _wander(self, now: float) -> None:
        if self._home is None:
            if not self.isVisible():
                return  # wait until the app has placed and shown him
            self._home = self.pos()
            self._fx, self._fy = float(self._home.x()), float(self._home.y())
            self._target = self._home
        if self._press is not None:
            return  # don't fight the user dragging him
        idle = (self.state == "idle" and not self._input.isVisible() and now > self._text_until
                and now - self._active_at > IDLE_BEFORE_WANDER)
        if not idle:
            self._target = self._home
        elif now > self._next_wander:
            x, y = clamp_spot(*wander_spot(self._roam_bounds(), random), *self._roam_bounds())
            self._target = QPoint(round(x), round(y))
            self._next_wander = now + random.uniform(*WANDER_EVERY)
        step = RETURN_STEP if self._target == self._home else WANDER_STEP
        nx, ny = step_toward((self._fx, self._fy), (self._target.x(), self._target.y()), step)
        if (round(nx), round(ny)) != (round(self._fx), round(self._fy)):
            self._fx, self._fy = nx, ny
            self.move(round(nx), round(ny))
        else:
            self._fx, self._fy = nx, ny

    def _send(self) -> None:
        text = self._input.text().strip()
        self._input.clear()
        if text:
            self.typed.emit(text)
            self._woke()

    def _tick(self) -> None:
        self._mouth += (self._level - self._mouth) * 0.45
        self._hearing *= 0.85
        self._shown_mood += (self._mood - self._shown_mood) * 0.08
        self._perk *= 0.88
        if self._level > 0:
            self._text_until = max(self._text_until, time.monotonic() + 2)
        self._wander(time.monotonic())
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press = (event.globalPosition().toPoint(), self.pos())
            self._woke()

    def mouseMoveEvent(self, event) -> None:
        if self._press:
            self.move(self._press[1] + event.globalPosition().toPoint() - self._press[0])

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._press:
            moved = (event.globalPosition().toPoint() - self._press[0]).manhattanLength()
            self._press = None
            if moved < 5:
                self.poked.emit()
                self._input.setVisible(True)
                self.activateWindow()
                self._input.setFocus()
            else:  # he was dragged: here is his new home to live at and return to
                self._home = self.pos()
                self._fx, self._fy = float(self._home.x()), float(self._home.y())
                self._target = self._home

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self._input.hide()

    def contextMenuEvent(self, event) -> None:
        self.menu_requested.emit(event.globalPos())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        now = time.monotonic()
        painter.save()
        painter.translate(0, math.sin(now * 2) * 3 - self._perk * 12)
        if self._shown_mood < -0.7 and self._level > 0:
            painter.translate(random.uniform(-1.5, 1.5), 0)
        self._draw_body(painter, now)
        self._draw_face(painter, now)
        painter.restore()
        if now < self._text_until:
            self._draw_bubble(painter)
        self._draw_status(painter)
        if self.sees:
            self._draw_sight(painter, QPointF(WIDTH - 26, 24), QColor("#e4572e"))
        if self.watches:
            self._draw_sight(painter, QPointF(WIDTH - 26, 46), QColor("#2e9ce4"))

    def _draw_sight(self, painter: QPainter, spot: QPointF, color: QColor) -> None:
        painter.setPen(QPen(INK, 2))
        painter.setBrush(color)
        painter.drawEllipse(spot, 9, 9)
        painter.setPen(Qt.NoPen)
        painter.setBrush(Qt.white)
        painter.drawEllipse(spot, 3.5, 3.5)

    def _draw_body(self, painter: QPainter, now: float) -> None:
        x, y = CENTER.x(), CENTER.y()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 45))
        painter.drawEllipse(QPointF(x, y + 118), 52, 7)
        painter.setPen(QPen(INK, 3, Qt.SolidLine, Qt.RoundCap))
        sway = math.sin(now * 3) * 5 + self._mouth * 6
        stalk = QPainterPath(QPointF(x + 8, y - 70))
        stalk.quadTo(x + 14, y - 92, x + 26 + sway, y - 98)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(stalk)
        is_off = self.is_deaf or self.state == "nap"
        light = "#9aa0a6" if is_off else "#5ad469" if self._hearing > 0.25 else "#e4572e"
        size = 7 if is_off else 7 + self._hearing * 4
        painter.setBrush(QColor(light))
        painter.drawEllipse(QPointF(x + 28 + sway, y - 100), size, size)
        anger = max(0.0, -self._shown_mood)
        shade = QRadialGradient(QPointF(x - 20, y - 40), 130)
        shade.setColorAt(0, QColor(255, int(255 - 40 * anger), int(255 - 50 * anger)))
        shade.setColorAt(1, QColor(222, int(222 - 70 * anger), int(230 - 80 * anger)))
        painter.setBrush(shade)
        for side in (-1, 1):
            painter.drawRoundedRect(QRectF(x + side * 20 - 11, y + 90, 22, 26), 10, 10)
            painter.save()
            painter.translate(x + side * 36, y + 42)
            painter.rotate(-side * (24 + anger * 45 + self._mouth * 25))
            painter.drawRoundedRect(QRectF(-8, 0, 16, 40), 8, 8)
            painter.restore()
        painter.drawRoundedRect(QRectF(x - 38, y + 20, 76, 84), 34, 34)
        painter.drawEllipse(QPointF(x, y - 14), 76, 60)

    def _draw_face(self, painter: QPainter, now: float) -> None:
        x, y = CENTER.x(), CENTER.y()
        if now > self._blink_at + 0.13:
            self._blink_at = now + random.uniform(2, 5)
        is_closed = now > self._blink_at or self.state in ("nap", "waking")
        look = math.sin(now * 0.7) * 4 if self.state != "thinking" else 7
        lift = -6 if self.state == "thinking" else 0
        for side in (-1, 1):
            eye = QPointF(x + side * 30 + look, y - 18 + lift)
            painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
            if is_closed:
                painter.drawLine(QPointF(eye.x() - 11, eye.y()), QPointF(eye.x() + 11, eye.y()))
            else:
                painter.setBrush(INK)
                painter.drawEllipse(eye, 11, 15)
                painter.setPen(Qt.NoPen)
                painter.setBrush(Qt.white)
                painter.drawEllipse(eye + QPointF(-3, -6), 3.5, 3.5)
            painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
            tilt = -self._shown_mood * 9 + 2
            painter.drawLine(QPointF(eye.x() - side * 12, eye.y() - 24 + tilt),
                             QPointF(eye.x() + side * 13, eye.y() - 24 - tilt))
        self._draw_mouth(painter, x + look * 0.6, y + 18)

    def _draw_mouth(self, painter: QPainter, x: float, y: float) -> None:
        if self._mouth > 0.05:
            painter.setBrush(INK)
            painter.setPen(Qt.NoPen)
            height = 4 + self._mouth * 18
            painter.drawEllipse(QPointF(x, y), 13 - self._mouth * 3, height)
            painter.setBrush(QColor("#e4572e"))
            painter.drawEllipse(QPointF(x, y + height * 0.5), 6, height * 0.35)
            return
        painter.setBrush(Qt.NoBrush)
        curve = QPainterPath(QPointF(x - 13, y))
        curve.quadTo(x, y + self._shown_mood * 14 + 1, x + 13, y - 2)
        painter.drawPath(curve)

    def _draw_bubble(self, painter: QPainter) -> None:
        font = QFont("Trebuchet MS", 12, QFont.Bold)
        flags = Qt.AlignCenter | Qt.TextWordWrap
        inside = BUBBLE.adjusted(14, 8, -14, -18)
        painter.setFont(font)
        while painter.boundingRect(inside, flags, self._text).height() > inside.height() and font.pointSize() > 7:
            font.setPointSize(font.pointSize() - 1)
            painter.setFont(font)
        needed = painter.boundingRect(inside, flags, self._text)
        box = QRectF(BUBBLE.x(), BUBBLE.bottom() - 12 - needed.height() - 20, BUBBLE.width(), needed.height() + 20)
        shape = QPainterPath()
        shape.addRoundedRect(box, 16, 16)
        tail = QPainterPath(QPointF(140, box.bottom() - 2))
        tail.lineTo(152, box.bottom() + 13)
        tail.lineTo(166, box.bottom() - 2)
        painter.setPen(QPen(INK, 3))
        painter.setBrush(QColor("#fffdf7"))
        painter.drawPath(shape.united(tail))
        painter.drawText(box.adjusted(14, 8, -14, -8), flags, self._text)

    def _draw_status(self, painter: QPainter) -> None:
        text = STATUS["deaf"] if self.is_deaf and self.state == "idle" else STATUS[self.state]
        text = self.job if self.job and self.state == "idle" else text
        if not text or self._input.isVisible():
            return
        painter.setFont(QFont("Trebuchet MS", 9, QFont.Bold))
        width = painter.fontMetrics().horizontalAdvance(text) + 20
        box = QRectF(CENTER.x() - width / 2, HEIGHT - 32, width, 20)
        painter.setPen(Qt.NoPen)
        painter.setBrush(INK)
        painter.drawRoundedRect(box, 10, 10)
        painter.setPen(Qt.white)
        painter.drawText(box, Qt.AlignCenter, text)
