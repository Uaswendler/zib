"""Zib's body, painted to look like a soft 3D figure lit from the upper left.

Everything is a gradient drawn on the processor, so it costs the graphics card nothing.
"""
import math
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient

INK = QColor("#17171c")
OUTLINE = QColor(58, 60, 84, 190)  # keeps a white alien readable on a white window
SHADOW = QColor(52, 48, 92)
LAMP_OFF, LAMP_HEARING, LAMP_ON = QColor("#9aa0a6"), QColor("#5ad469"), QColor("#e4572e")


class Pose(NamedTuple):
    """How he's standing this frame."""
    sway: float     # antenna tip, sideways px
    mouth: float    # 0..1, how loud he's talking: his arms move with it
    anger: float    # 0..1, flushes him pink and lifts his arms
    lamp: QColor    # antenna light
    lamp_size: float


class Skin(NamedTuple):
    lit: QColor
    base: QColor
    shade: QColor
    rim: QColor


def skin(anger: float) -> Skin:
    """His colours from brightest to darkest, flushed pink as he gets angry."""
    def flush(red: int, green: int, blue: int) -> QColor:
        return QColor(red, round(green - 62 * anger), round(blue - 72 * anger))
    return Skin(lit=QColor(255, round(255 - 24 * anger), round(255 - 30 * anger)),
                base=flush(240, 241, 248), shade=flush(172, 174, 204), rim=flush(208, 212, 236))


def clear(color: QColor, alpha: int = 0) -> QColor:
    return QColor(color.red(), color.green(), color.blue(), alpha)


def soft_spot(painter: QPainter, center: QPointF, rx: float, ry: float, color: QColor, alpha: int) -> None:
    """A blurry-edged oval: a highlight, a glow or a shadow."""
    painter.save()
    painter.translate(center)
    painter.scale(rx, ry)
    glow = QRadialGradient(QPointF(0, 0), 1)
    glow.setColorAt(0, clear(color, alpha))
    glow.setColorAt(0.5, clear(color, round(alpha * 0.55)))
    glow.setColorAt(1, clear(color))
    painter.setPen(Qt.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(QPointF(0, 0), 1, 1)
    painter.restore()


def solid(painter: QPainter, shape: QPainterPath, tones: Skin) -> None:
    """Fill a shape as if it were round: lit upper left, dark lower right, light bouncing off the edge."""
    box = shape.boundingRect()
    reach = max(box.width(), box.height())
    light = QRadialGradient(QPointF(box.center().x() + box.width() * 0.02, box.center().y() + box.height() * 0.02),
                            reach * 0.66,
                            QPointF(box.left() + box.width() * 0.32, box.top() + box.height() * 0.24))
    light.setColorAt(0, tones.lit)
    light.setColorAt(0.4, tones.base)
    light.setColorAt(0.86, tones.shade)
    light.setColorAt(1, tones.rim)
    painter.setPen(QPen(OUTLINE, 1.6))
    painter.setBrush(light)
    painter.drawPath(shape)


def oval(center: QPointF, rx: float, ry: float) -> QPainterPath:
    shape = QPainterPath()
    shape.addEllipse(center, rx, ry)
    return shape


def torso(x: float, y: float) -> QPainterPath:
    """A pear: narrow under the head, round at the belly."""
    shape = QPainterPath(QPointF(x, y + 16))
    shape.cubicTo(x + 30, y + 16, x + 44, y + 52, x + 43, y + 74)
    shape.cubicTo(x + 42, y + 98, x + 24, y + 107, x, y + 107)
    shape.cubicTo(x - 24, y + 107, x - 42, y + 98, x - 43, y + 74)
    shape.cubicTo(x - 44, y + 52, x - 30, y + 16, x, y + 16)
    return shape


def head(x: float, y: float) -> QPainterPath:
    """A little wider at the cheeks than at the crown."""
    shape = QPainterPath(QPointF(x, y - 78))
    shape.cubicTo(x + 44, y - 78, x + 79, y - 48, x + 79, y - 10)
    shape.cubicTo(x + 79, y + 28, x + 42, y + 47, x, y + 47)
    shape.cubicTo(x - 42, y + 47, x - 79, y + 28, x - 79, y - 10)
    shape.cubicTo(x - 79, y - 48, x - 44, y - 78, x, y - 78)
    return shape


def draw_antenna(painter: QPainter, x: float, y: float, pose: Pose, tones: Skin) -> None:
    tip = QPointF(x + 28 + pose.sway, y - 102)
    stalk = QPainterPath(QPointF(x + 8, y - 72))
    stalk.quadTo(x + 13, y - 94, tip.x() - 2, tip.y() + 2)
    painter.setBrush(Qt.NoBrush)
    for color, width in ((OUTLINE, 7.0), (tones.shade, 4.6), (tones.lit, 1.8)):
        painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
        painter.drawPath(stalk)
    size = pose.lamp_size + 1
    if pose.lamp != LAMP_OFF:
        soft_spot(painter, tip, size * 2.4, size * 2.4, pose.lamp, 120)
    bulb = QRadialGradient(tip, size * 1.15, tip - QPointF(size * 0.35, size * 0.4))
    bulb.setColorAt(0, pose.lamp.lighter(165))
    bulb.setColorAt(0.5, pose.lamp)
    bulb.setColorAt(1, pose.lamp.darker(150))
    painter.setPen(QPen(clear(pose.lamp.darker(220), 200), 1.4))
    painter.setBrush(bulb)
    painter.drawEllipse(tip, size, size)
    soft_spot(painter, tip - QPointF(size * 0.35, size * 0.4), size * 0.42, size * 0.34, QColor(Qt.white), 235)


def draw_body(painter: QPainter, x: float, y: float, pose: Pose) -> None:
    tones = skin(pose.anger)
    soft_spot(painter, QPointF(x + 5, y + 119), 68, 11, QColor(Qt.black), 120)
    draw_antenna(painter, x, y, pose, tones)
    for side in (-1, 1):
        solid(painter, oval(QPointF(x + side * 21, y + 106), 17, 11.5), tones)

    belly = torso(x, y)
    solid(painter, belly, tones)
    painter.save()
    painter.setClipPath(belly)
    soft_spot(painter, QPointF(x + 4, y + 36), 58, 30, SHADOW, 135)   # the head's shadow on his chest
    soft_spot(painter, QPointF(x - 10, y + 72), 22, 20, QColor(Qt.white), 150)
    painter.restore()

    for side in (-1, 1):
        painter.save()
        painter.translate(x + side * 35, y + 44)
        painter.rotate(-side * (24 + pose.anger * 45 + pose.mouth * 25))
        arm = QPainterPath()
        arm.addRoundedRect(QRectF(-8.5, -2, 17, 44), 8.5, 8.5)
        solid(painter, arm, tones)
        painter.restore()

    skull = head(x, y)
    solid(painter, skull, tones)
    painter.save()
    painter.setClipPath(skull)
    soft_spot(painter, QPointF(x + 14, y + 50), 74, 26, SHADOW, 70)   # his chin turns away from the light
    soft_spot(painter, QPointF(x - 34, y - 52), 34, 18, QColor(Qt.white), 255)
    for side in (-1, 1):
        soft_spot(painter, QPointF(x + side * 52, y + 8), 17, 11, QColor(255, 120, 130), 60 + round(70 * pose.anger))
    painter.restore()


def draw_eye(painter: QPainter, center: QPointF, width: float, height: float, scale: float) -> None:
    """A glossy black eye: a cool glow low down, a big catch-light up high."""
    glass = QRadialGradient(QPointF(center.x() + width * 0.15, center.y() + height * 0.55), max(width, height) * 1.25)
    glass.setColorAt(0, QColor("#4d4a78"))
    glass.setColorAt(0.55, QColor("#1f1e2e"))
    glass.setColorAt(1, QColor("#0c0c12"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(glass)
    painter.drawEllipse(center, width, height)
    dot = min(3.8 * scale, height * 0.4)
    painter.setBrush(QColor(Qt.white))
    painter.drawEllipse(center + QPointF(-width * 0.3, -height * 0.42), dot, dot)
    painter.setBrush(QColor(255, 255, 255, 150))
    painter.drawEllipse(center + QPointF(width * 0.36, height * 0.42), dot * 0.45, dot * 0.45)


def pose_for(now: float, mouth: float, mood: float, hearing: float, is_off: bool) -> Pose:
    lamp = LAMP_OFF if is_off else LAMP_HEARING if hearing > 0.25 else LAMP_ON
    return Pose(sway=math.sin(now * 3) * 5 + mouth * 6, mouth=mouth, anger=min(1.0, max(0.0, -mood)),
                lamp=lamp, lamp_size=7 if is_off else 7 + hearing * 4)
