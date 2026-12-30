"""Zib's face: his expressions, and how to draw one. Needs no window, so clips of him can use it too."""
import math
from typing import NamedTuple

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from zib import body

INK = body.INK
TONGUE = QColor("#e4572e")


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


def draw_face(painter: QPainter, center: QPointF, look: Look, mouth: float, is_closed: bool,
              activity: str, now: float) -> None:
    """`mouth` is how loud he is talking, 0 to 1; `activity` is "thinking", "working" or nothing."""
    x, y = center.x(), center.y()
    gaze, lift = {"thinking": (7, -6), "working": (math.sin(now * 2.6) * 8, 5)}.get(  # up and away, or reading along
        activity, (math.sin(now * 0.7) * 4, 0))
    for side in (-1, 1):
        eye = QPointF(x + side * 30 + gaze, y - 18 + lift)
        painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
        if is_closed:
            painter.drawLine(QPointF(eye.x() - 11, eye.y()), QPointF(eye.x() + 11, eye.y()))
        else:
            width = 11 * look.pupil
            height = 15 * look.pupil * (1 - 0.5 * max(0.0, look.lid))
            if look.lid < 0:  # surprised: eyes fly wider
                height *= (1 - look.lid * 0.4)
                width *= (1 - look.lid * 0.2)
            middle = QPointF(eye.x(), eye.y() + 4.2 * max(0.0, look.lid))  # droopy eyes sit lower
            body.draw_eye(painter, middle, width, height, look.pupil)
        painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
        tip = look.brow_tilt * 10
        raised = look.brow_lift + (look.smirk * 5 if side == 1 else -look.smirk * 1.5)
        brow_y = eye.y() - 24 - raised
        painter.drawLine(QPointF(eye.x() - side * 12, brow_y + tip), QPointF(eye.x() + side * 13, brow_y - tip))
    _draw_mouth(painter, x + gaze * 0.6, y + 18, look, mouth)


def _draw_mouth(painter: QPainter, x: float, y: float, look: Look, mouth: float) -> None:
    if mouth > 0.05:  # talking: an animated open mouth, regardless of mood
        painter.setBrush(INK)
        painter.setPen(Qt.NoPen)
        height = 4 + mouth * 18
        painter.drawEllipse(QPointF(x, y), 13 - mouth * 3, height)
        painter.setBrush(TONGUE)
        painter.drawEllipse(QPointF(x, y + height * 0.5), 6, height * 0.35)
        return
    if look.gape > 0.25:  # surprised: a round O
        painter.setBrush(INK)
        painter.setPen(Qt.NoPen)
        radius = 4 + look.gape * 6
        painter.drawEllipse(QPointF(x, y + 2), radius * 0.85, radius)
        return
    painter.setPen(QPen(INK, 4, Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    corner = look.smirk * 5  # a one-sided lift for the smirk
    curve = QPainterPath(QPointF(x - 13, y + corner))
    curve.quadTo(x, y + look.mouth * 14 + 1, x + 13, y - 2 - corner)
    painter.drawPath(curve)
