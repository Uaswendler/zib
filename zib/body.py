"""Zib's body, painted to look like one soft 3D figure lit from the upper left.

His head, belly, arms and feet are one continuous outline, so no line ever separates them.
Everything is a gradient drawn on the processor, so it costs the graphics card nothing.
"""
import math
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient

INK = QColor("#17171c")
SHADOW = QColor(52, 48, 92)
LAMP_OFF, LAMP_HEARING, LAMP_ON = QColor("#9aa0a6"), QColor("#5ad469"), QColor("#e4572e")
LAMP_THINKING, LAMP_WORKING = QColor("#f2b632"), QColor("#8b5cf6")
LAMPS = {"": LAMP_ON, "thinking": LAMP_THINKING, "working": LAMP_WORKING}


class Pose(NamedTuple):
    """How he's standing this frame."""
    sway: float     # antenna tip, sideways px
    mouth: float    # 0..1, how loud he's talking: his arms move with it
    anger: float    # 0..1, flushes him pink and lifts his arms
    lamp: QColor    # antenna light
    lamp_size: float
    left: float = 0.0   # extra lift of each arm, in degrees, for busy hands
    right: float = 0.0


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


def right_edge(arm_angle: float) -> list[tuple[float, float]]:
    """Points down his right side, crown to crotch, around (0, 0): head, neck, arm, belly, foot."""
    turn = math.radians(arm_angle)
    along, across = (math.sin(turn), math.cos(turn)), (math.cos(turn), -math.sin(turn))

    def arm(out: float, up: float) -> tuple[float, float]:
        return (36 + along[0] * out + across[0] * up, 53 + along[1] * out + across[1] * up)

    return [(0, -78), (41, -69), (70, -43), (79, -9), (71, 19), (53, 35), (45, 43),
            arm(16, 9), arm(31, 9.5), arm(40, 6), arm(43, 0), arm(40, -6), arm(31, -9), arm(17, -8.5),
            (42, 76), (42, 90), (40, 100), (38, 109), (31, 116), (19, 117), (8, 113), (0, 108)]


def silhouette(right_arm: float, left_arm: float | None = None) -> QPainterPath:
    """All of him as one smooth closed curve, so there are no joins to show. Arms match unless both are given."""
    left = right_edge(right_arm if left_arm is None else left_arm)
    points = right_edge(right_arm) + [(-x, y) for x, y in reversed(left[1:-1])]
    count = len(points)

    def slope(i: int) -> tuple[float, float]:
        (ax, ay), (bx, by) = points[i - 1], points[(i + 1) % count]
        length = math.hypot(bx - ax, by - ay)
        return ((bx - ax) / length, (by - ay) / length)

    shape = QPainterPath(QPointF(*points[0]))
    for i, (x, y) in enumerate(points):
        nx, ny = points[(i + 1) % count]
        reach = math.hypot(nx - x, ny - y) * 0.36
        (sx, sy), (ex, ey) = slope(i), slope((i + 1) % count)
        shape.cubicTo(x + sx * reach, y + sy * reach, nx - ex * reach, ny - ey * reach, nx, ny)
    return shape


def draw_antenna(painter: QPainter, pose: Pose, tones: Skin) -> None:
    tip = QPointF(28 + pose.sway, -102)
    stalk = QPainterPath(QPointF(7, -70))
    stalk.quadTo(13, -94, tip.x() - 2, tip.y() + 2)
    painter.setBrush(Qt.NoBrush)
    for color, width in ((clear(tones.shade.darker(150), 70), 7.5), (tones.shade, 5.6), (tones.base, 3.6), (tones.lit, 1.6)):
        painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
        painter.drawPath(stalk)
    size = pose.lamp_size + 1
    if pose.lamp != LAMP_OFF:
        soft_spot(painter, tip, size * 2.4, size * 2.4, pose.lamp, 120)
    bulb = QRadialGradient(tip, size * 1.15, tip - QPointF(size * 0.35, size * 0.4))
    bulb.setColorAt(0, pose.lamp.lighter(165))
    bulb.setColorAt(0.5, pose.lamp)
    bulb.setColorAt(1, pose.lamp.darker(150))
    painter.setPen(Qt.NoPen)
    painter.setBrush(bulb)
    painter.drawEllipse(tip, size, size)
    soft_spot(painter, tip - QPointF(size * 0.35, size * 0.4), size * 0.42, size * 0.34, QColor(Qt.white), 235)


def draw_body(painter: QPainter, x: float, y: float, pose: Pose) -> None:
    tones = skin(pose.anger)
    lift = 46 + pose.anger * 34 + pose.mouth * 22
    whole = silhouette(min(92.0, lift + pose.right), min(92.0, lift + pose.left))
    white = QColor(Qt.white)
    painter.save()
    painter.translate(x, y)
    soft_spot(painter, QPointF(5, 119), 68, 11, QColor(Qt.black), 120)
    draw_antenna(painter, pose, tones)
    painter.setBrush(Qt.NoBrush)
    haze = tones.shade.darker(150)  # so a white alien still reads on a white window
    for width, alpha in ((5.0, 24), (2.4, 60)):
        painter.setPen(QPen(clear(haze, alpha), width))
        painter.drawPath(whole)
    painter.setPen(Qt.NoPen)
    painter.setBrush(tones.base)
    painter.drawPath(whole)

    painter.setClipPath(whole, Qt.IntersectClip)
    painter.setBrush(Qt.NoBrush)
    for width in range(3, 46, 3):  # he curves away from you toward his edges; many faint steps, so no rings show
        painter.setPen(QPen(clear(tones.shade, 15), width))
        painter.drawPath(whole)
    soft_spot(painter, QPointF(52, 26), 62, 52, tones.shade, 200)    # far side of his head
    soft_spot(painter, QPointF(34, 84), 42, 46, tones.shade, 170)    # far side of his belly
    soft_spot(painter, QPointF(4, 52), 66, 24, SHADOW, 58)           # his head shades his chest, with no hard edge
    soft_spot(painter, QPointF(-28, -40), 62, 46, tones.lit, 255)
    soft_spot(painter, QPointF(-34, -52), 32, 17, white, 255)
    soft_spot(painter, QPointF(-11, 78), 27, 24, tones.lit, 235)
    for side in (-1, 1):
        soft_spot(painter, QPointF(side * 58 - 3, 74), 12, 12, tones.lit, 120)
        soft_spot(painter, QPointF(side * 21 - 4, 103), 11, 6, tones.lit, 150)
        soft_spot(painter, QPointF(side * 52, 8), 17, 11, QColor(255, 120, 130), 60 + round(70 * pose.anger))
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


def pose_for(now: float, mouth: float, mood: float, hearing: float, is_off: bool, activity: str = "") -> Pose:
    """`activity` is "thinking", "working" or nothing: it sets the antenna light and whether his hands are busy."""
    activity = "" if is_off else activity
    lamp = LAMP_OFF if is_off else LAMP_HEARING if hearing > 0.25 else LAMPS[activity]
    pulse = (1 + math.sin(now * (7 if activity == "working" else 3.5))) * 1.5 if activity else 0
    left, right = (22 + math.sin(now * 11) * 18, 22 + math.sin(now * 11 + 2.4) * 18) if activity == "working" else (0, 0)
    return Pose(sway=math.sin(now * 3) * 5 + mouth * 6, mouth=mouth, anger=min(1.0, max(0.0, -mood)),
                lamp=lamp, lamp_size=7 if is_off else 7 + hearing * 4 + pulse, left=left, right=right)
