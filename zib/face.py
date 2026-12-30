"""Zib's body: a small white alien drawn on a see-through window."""
import math
import random
import time
from typing import NamedTuple

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from zib import body

WIDTH, HEIGHT = 320, 430
BUBBLE = QRectF(10, 8, 300, 132)
CENTER = QPointF(160, 262)
INK = body.INK
BUBBLE_SECONDS = 6.0
GHOST_OPACITY = 0.12        # how much of him shows while something is fullscreen
GHOST_TALKING_OPACITY = 0.9  # but his words must be readable
FADE_STEP = 0.06            # per frame, so about half a second
FRAME_MS = 33
STATUS = {"waking": "waking up...", "thinking": "thinking...", "nap": "napping", "deaf": "mic off", "idle": ""}

IDLE_BEFORE_WANDER = 25.0      # left alone this long, he starts roaming the desktop
WANDER_EVERY = (10.0, 26.0)    # random seconds between picking a new spot to amble to
WANDER_STEP = 2.0              # px per frame while wandering off (slow amble)
RETURN_STEP = 7.0             # px per frame heading home when you come back (quicker, attentive)

BORED_AFTER_SECONDS = 20.0    # ignored this long, his face goes slack and bored (before he wanders at 25s)
FLASH_DECAY = 0.93            # how fast a momentary reaction (surprise, glee) fades back to baseline
SAY_HOW_LONG_AFTER = 60.0    # work longer than this shows its minutes
WORTH_A_HOP_SECONDS = 3.0    # finishing work that took this long earns a little hop
MOOD_JUMP = 0.22             # a mood swing bigger than this flashes delight (up) or anger (down)


class Look(NamedTuple):
    """One facial expression as a few numbers the painter reads. All blend-able."""
    brow_tilt: float   # inner brow ends: + angles them down (angry), - raises them (surprised/happy)
    brow_lift: float   # brows shifted up (+) or down (-)
    lid: float         # upper lids: + droop shut (bored/smug), - fly open wide (surprised)
    pupil: float       # eye/pupil size, 1.0 = normal
    mouth: float       # mouth curve: -1 frown .. +1 grin
    smirk: float       # one-sided lift of mouth and brow (smug)
    gape: float        # mouth hanging open in an O (surprised)


NEUTRAL = Look(brow_tilt=0.1, brow_lift=0.0, lid=0.0, pupil=1.0, mouth=0.0, smirk=0.0, gape=0.0)
EXPRESSIONS = {
    "neutral": NEUTRAL,
    "angry": Look(1.0, -2.0, 0.2, 0.9, -0.7, 0.0, 0.0),
    "smug": Look(-0.2, 1.5, 0.45, 0.95, 0.25, 1.0, 0.0),
    "bored": Look(0.0, -1.0, 0.6, 0.9, -0.15, 0.1, 0.0),
    "surprised": Look(-0.9, 7.0, -0.3, 1.35, 0.1, 0.0, 1.0),
    "delighted": Look(-0.5, 3.0, -0.05, 1.15, 1.0, 0.0, 0.1),
    "thinking": Look(0.25, 2.0, 0.1, 1.0, -0.05, 0.25, 0.0),
    "working": Look(0.2, -2.0, 0.4, 0.95, 0.15, 0.35, 0.0),
}


def blend(a: Look, b: Look, t: float) -> Look:
    """Mix two looks: t=0 is a, t=1 is b."""
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    return Look(*(av + (bv - av) * t for av, bv in zip(a, b)))


def baseline_look(mood: float) -> Look:
    """His resting face for a given mood, before any passing reaction."""
    return Look(brow_tilt=-mood * 0.5 + 0.1, brow_lift=mood * 1.5, lid=0.12 * max(0.0, -mood - 0.3),
                pupil=1.0, mouth=mood * 0.5, smirk=0.0, gape=0.0)


def target_look(mood: float, state: str, level: float, idle_seconds: float,
                flash: str | None, flash_mix: float, is_working: bool = False) -> Look:
    """What his face should be aiming at this instant, from mood, state and what's happening."""
    base = baseline_look(mood)
    if flash is not None and flash_mix > 0.02:
        return blend(base, EXPRESSIONS[flash], min(1.0, flash_mix))   # a passing reaction wins
    if state == "thinking":
        return blend(base, EXPRESSIONS["thinking"], 0.85)
    if is_working:
        return blend(base, EXPRESSIONS["working"], 0.85)
    if level > 0.08 and mood > 0.25:
        return blend(base, EXPRESSIONS["smug"], 0.7)                  # talking in a good mood = smug
    if idle_seconds > BORED_AFTER_SECONDS and mood > -0.3:
        return blend(base, EXPRESSIONS["bored"], min(1.0, (idle_seconds - BORED_AFTER_SECONDS) / 12))
    return base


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
        self.job = ""  # what he is busy with, in words
        self._job_starts: dict[str, float] = {}  # when each part of the current work began
        self._job_since = 0.0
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
        self._look = NEUTRAL               # his current (smoothed) expression
        self._flash_name = "neutral"       # a momentary reaction (surprised/delighted/angry)
        self._flash_mix = 0.0              # how strong that reaction is right now, decays each frame
        self._input = QLineEdit(self)
        self._input.setGeometry(30, HEIGHT - 36, WIDTH - 60, 30)
        self._input.setPlaceholderText("Type to Zib, Enter to send")
        self._input.setMaxLength(500)
        self._input.setStyleSheet(
            "QLineEdit{background:#fffdf7;color:#17171c;border:2px solid #17171c;border-radius:12px;padding:2px 10px;}"
            "QLineEdit:focus{border-color:#e4572e;}")
        self._input.returnPressed.connect(self._send)
        self._input.hide()
        self.is_ghost, self._opacity = False, 1.0
        self._timer = QTimer(self, interval=FRAME_MS, timeout=self._tick)
        self._timer.start()

    def say(self, text: str) -> None:
        self._text, self._text_until = text, time.monotonic() + BUBBLE_SECONDS
        self._woke()

    def set_ghost(self, is_ghost: bool) -> None:
        """Fade almost away and let clicks through to whatever is behind him, or come back."""
        if is_ghost == self.is_ghost:
            return
        self.is_ghost = is_ghost
        self._target = self._home or self._target
        if self.windowHandle() is not None:
            self.windowHandle().setFlag(Qt.WindowTransparentForInput, is_ghost)

    def _fade(self, now: float) -> None:
        aim = 1.0 if not self.is_ghost else GHOST_TALKING_OPACITY if now < self._text_until else GHOST_OPACITY
        gap = aim - self._opacity
        if gap:
            self._opacity = aim if abs(gap) <= FADE_STEP else self._opacity + math.copysign(FADE_STEP, gap)
            self.setWindowOpacity(self._opacity)

    def set_level(self, level: float) -> None:
        self._level = level

    def set_hearing(self, peak: float) -> None:
        """Light the antenna when the microphone picks something up."""
        level = max(self._hearing, min(1.0, peak / 0.01))
        if self._hearing < 0.2 and level > 0.5:
            self._flash("surprised")   # a sudden sound after quiet makes him jump
        self._hearing = level

    def set_mood(self, mood: float) -> None:
        delta = mood - self._mood
        if delta > MOOD_JUMP:
            self._flash("delighted")
        elif delta < -MOOD_JUMP:
            self._flash("angry")
        self._mood = mood

    def express(self, name: str) -> None:
        """Make a face on purpose, for a moment — e.g. face.express('smug')."""
        if name in EXPRESSIONS:
            self._flash(name)

    def _flash(self, name: str) -> None:
        self._flash_name, self._flash_mix = name, 1.0

    @property
    def is_working(self) -> bool:
        return bool(self.job) and self.state == "idle"

    def set_job(self, label: str) -> None:
        """Show what he is busy with; an empty label means he has finished."""
        now = time.monotonic()
        if label:
            self._job_starts = {label: now, **self._job_starts}  # one that shows again keeps its clock
            self._job_since = self._job_starts[label]
        elif self.job:
            is_worth_a_hop = now - min(self._job_starts.values()) >= WORTH_A_HOP_SECONDS
            self._job_starts = {}
        is_finished = bool(self.job) and not label
        self.job = label
        self._woke(now)
        if is_finished and is_worth_a_hop:
            self._perk = 1.0

    def status(self, now: float) -> str:
        """The words under his feet."""
        if not self.is_working:
            return STATUS["deaf"] if self.is_deaf and self.state == "idle" else STATUS[self.state]
        minutes = int((now - self._job_since) // 60)
        return f"{self.job} {minutes} min" if now - self._job_since >= SAY_HOW_LONG_AFTER else self.job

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
        idle = (self.state == "idle" and not self.is_ghost and not self.job and not self._input.isVisible() and now > self._text_until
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
        self._flash_mix *= FLASH_DECAY
        now = time.monotonic()
        aim = target_look(self._shown_mood, self.state, self._level, now - self._active_at,
                          self._flash_name if self._flash_mix > 0.02 else None, self._flash_mix, self.is_working)
        self._look = blend(self._look, aim, 0.18)  # ease toward it, so faces morph instead of snapping
        if self._level > 0:
            self._text_until = max(self._text_until, now + 2)
        self._wander(now)
        self._fade(now)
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
        is_off = self.is_deaf or self.state == "nap"
        body.draw_body(painter, CENTER.x(), CENTER.y(),
                       body.pose_for(now, self._mouth, self._shown_mood, self._hearing, is_off, self._activity))

    @property
    def _activity(self) -> str:
        return "working" if self.is_working else "thinking" if self.state == "thinking" else ""

    def _draw_face(self, painter: QPainter, now: float) -> None:
        x, y = CENTER.x(), CENTER.y()
        if now > self._blink_at + 0.13:
            self._blink_at = now + random.uniform(2, 5)
        is_closed = now > self._blink_at or self.state in ("nap", "waking")
        emote = self._look
        gaze, lift = {"thinking": (7, -6), "working": (math.sin(now * 2.6) * 8, 5)}.get(  # up and away, or reading along
            self._activity, (math.sin(now * 0.7) * 4, 0))
        for side in (-1, 1):
            eye = QPointF(x + side * 30 + gaze, y - 18 + lift)
            painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
            if is_closed:
                painter.drawLine(QPointF(eye.x() - 11, eye.y()), QPointF(eye.x() + 11, eye.y()))
            else:
                width = 11 * emote.pupil
                height = 15 * emote.pupil * (1 - 0.5 * max(0.0, emote.lid))
                if emote.lid < 0:  # surprised: eyes fly wider
                    height *= (1 - emote.lid * 0.4)
                    width *= (1 - emote.lid * 0.2)
                center = QPointF(eye.x(), eye.y() + 4.2 * max(0.0, emote.lid))  # droopy eyes sit lower
                body.draw_eye(painter, center, width, height, emote.pupil)
            painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
            tip = emote.brow_tilt * 10
            raised = emote.brow_lift + (emote.smirk * 5 if side == 1 else -emote.smirk * 1.5)
            brow_y = eye.y() - 24 - raised
            painter.drawLine(QPointF(eye.x() - side * 12, brow_y + tip),
                             QPointF(eye.x() + side * 13, brow_y - tip))
        self._draw_mouth(painter, x + gaze * 0.6, y + 18, emote)

    def _draw_mouth(self, painter: QPainter, x: float, y: float, emote: Look) -> None:
        if self._mouth > 0.05:  # talking: an animated open mouth, regardless of mood
            painter.setBrush(INK)
            painter.setPen(Qt.NoPen)
            height = 4 + self._mouth * 18
            painter.drawEllipse(QPointF(x, y), 13 - self._mouth * 3, height)
            painter.setBrush(QColor("#e4572e"))
            painter.drawEllipse(QPointF(x, y + height * 0.5), 6, height * 0.35)
            return
        if emote.gape > 0.25:  # surprised: a round O
            painter.setBrush(INK)
            painter.setPen(Qt.NoPen)
            radius = 4 + emote.gape * 6
            painter.drawEllipse(QPointF(x, y + 2), radius * 0.85, radius)
            return
        painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        corner = emote.smirk * 5  # a one-sided lift for the smirk
        curve = QPainterPath(QPointF(x - 13, y + corner))
        curve.quadTo(x, y + emote.mouth * 14 + 1, x + 13, y - 2 - corner)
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
        now = time.monotonic()
        text = self.status(now)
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
        if self._activity:  # a light running along the label, so it never looks stuck
            spot = QPointF(box.left() + 12 + (box.width() - 24) * (0.5 - 0.5 * math.cos(now * 2.4)), box.bottom() - 1.5)
            painter.setPen(Qt.NoPen)
            painter.setBrush(body.LAMPS[self._activity])
            painter.drawRoundedRect(QRectF(spot.x() - 10, spot.y() - 1.5, 20, 3), 1.5, 1.5)
