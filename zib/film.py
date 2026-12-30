"""Makes a short clip of Zib saying a line, to share. It is given his words and his voice, and nothing else."""
import math
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from zib import body, portrait
from zib.voice import OUTPUT_RATE

SIDE = 1080                 # square, so it fits every feed
FPS = 30
LEAD_SECONDS, TAIL_SECONDS = 0.5, 1.6    # a look before he speaks, and a smug one after
MAX_SECONDS = 30
LINK = "github.com/Uaswendler/zib"

GLOW, FLAME, EMBER = QColor("#ff9a3d"), QColor("#f0692f"), QColor("#e4572e")
PAPER, INK = QColor("#fffdf7"), body.INK
RAYS = 14
FACE = "Trebuchet MS"
ZIB_SCALE = 2.45
ZIB_AT = QPointF(SIDE / 2, 708)
BUBBLE = QRectF(70, 44, SIDE - 140, 352)
STRIP = QRectF(0, SIDE - 64, SIDE, 64)  # the credit, under his feet
BUBBLE_INSIDE = BUBBLE.adjusted(48, 34, -48, -34)
LARGEST, SMALLEST = 74, 12   # letter height, in pixels


def loudness(sound: np.ndarray, frames: int) -> np.ndarray:
    """How open his mouth is in each frame, eased the way his face on the desktop is."""
    step = OUTPUT_RATE // FPS
    padded = np.zeros(frames * step, np.float32)
    kept = sound[:len(padded)]
    padded[:len(kept)] = kept
    raw = np.minimum(1.0, np.sqrt(np.mean(padded.reshape(frames, step) ** 2, axis=1)) * 7)
    eased, now = np.zeros(frames), 0.0
    for i, level in enumerate(raw):
        now += (level - now) * 0.45
        eased[i] = now
    return eased


def words_shown(line: str, progress: float) -> int:
    """How many words he has got to, judging by how long each is to say."""
    words = line.split()
    if progress <= 0:
        return 0
    lengths = np.cumsum([len(word) + 2 for word in words])
    return int(np.searchsorted(lengths, progress * lengths[-1])) + 1 if progress < 1 else len(words)


def lay_out(line: str) -> tuple[QFont, list[tuple[str, float, float]]]:
    """The biggest letters that fit the bubble, and where each word goes. Words never move once shown."""
    for size in range(LARGEST, SMALLEST - 1, -2):
        font = QFont(FACE)
        font.setPixelSize(size)
        font.setBold(True)
        metrics = QFontMetricsF(font)
        rows: list[list[str]] = [[]]
        for word in line.split():
            if rows[-1] and metrics.horizontalAdvance(" ".join([*rows[-1], word])) > BUBBLE_INSIDE.width():
                rows.append([])
            rows[-1].append(word)
        height = metrics.lineSpacing() * len(rows)
        widest = max(metrics.horizontalAdvance(" ".join(row)) for row in rows)
        if (height <= BUBBLE_INSIDE.height() and widest <= BUBBLE_INSIDE.width()) or size == SMALLEST:
            break
    placed, y = [], BUBBLE_INSIDE.center().y() - height / 2 + metrics.ascent()
    for row in rows:
        x = BUBBLE_INSIDE.center().x() - metrics.horizontalAdvance(" ".join(row)) / 2
        for word in row:
            placed.append((word, x, y))
            x += metrics.horizontalAdvance(word + " ")
        y += metrics.lineSpacing()
    return font, placed


def _draw_backdrop(painter: QPainter, now: float) -> None:
    painter.fillRect(0, 0, SIDE, SIDE, FLAME)
    painter.setPen(Qt.NoPen)
    painter.setBrush(EMBER)
    wedge = 360 / RAYS
    reach = QRectF(ZIB_AT.x() - SIDE * 1.2, ZIB_AT.y() - SIDE * 1.2, SIDE * 2.4, SIDE * 2.4)
    for i in range(RAYS):
        painter.drawPie(reach, round((i * wedge + now * 5) * 16), round(wedge / 2 * 16))
    body.soft_spot(painter, ZIB_AT, 430, 400, GLOW, 210)


def _draw_bubble(painter: QPainter, font: QFont, placed: list[tuple[str, float, float]], shown: int, pop: float) -> None:
    painter.save()
    foot = QPointF(BUBBLE.center().x() - 70, BUBBLE.bottom() + 74)  # left of his antenna
    painter.translate(foot)
    painter.scale(pop, pop)
    painter.translate(-foot)
    shape = QPainterPath()
    shape.addRoundedRect(BUBBLE, 48, 48)
    tail = QPainterPath(QPointF(foot.x() - 52, BUBBLE.bottom() - 6))
    tail.lineTo(foot)
    tail.lineTo(foot.x() + 14, BUBBLE.bottom() - 6)
    shape = shape.united(tail)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(23, 23, 28, 60))
    painter.drawPath(shape.translated(10, 14))
    painter.setPen(QPen(INK, 9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(PAPER)
    painter.drawPath(shape)
    painter.setFont(font)
    for word, x, y in placed[:shown]:
        painter.drawText(QPointF(x, y), word)
    painter.restore()


def _draw_zib(painter: QPainter, now: float, mouth: float, look: portrait.Look, is_closed: bool) -> None:
    painter.save()
    painter.translate(ZIB_AT.x(), ZIB_AT.y() + math.sin(now * 2) * 7 - mouth * 10)
    painter.scale(ZIB_SCALE, ZIB_SCALE)
    middle = QPointF(0, 0)
    body.draw_body(painter, 0, 0, body.pose_for(now, mouth, 0.3, 0.0, False))
    portrait.draw_face(painter, middle, look, mouth, is_closed, "", now)
    painter.restore()


def _draw_credit(painter: QPainter) -> None:
    font = QFont(FACE)
    font.setPixelSize(30)
    font.setBold(True)
    painter.fillRect(STRIP, INK)
    painter.setFont(font)
    painter.setPen(PAPER)
    painter.drawText(STRIP, Qt.AlignCenter, f"roasted by Zib  \u00b7  {LINK}")


def _look_at(now: float, end: float) -> portrait.Look:
    """Unimpressed while he looks you over, sharp while he speaks, smug once it has landed."""
    looks = portrait.EXPRESSIONS
    sharp = portrait.blend(looks["angry"], looks["smug"], 0.45)
    if now < LEAD_SECONDS:
        return portrait.blend(looks["bored"], sharp, max(0.0, now / LEAD_SECONDS * 2 - 1))
    return portrait.blend(sharp, looks["smug"], min(1.0, max(0.0, (now - end) * 4)))


def draw_frame(line_layout, now: float, end: float, line: str, mouth: float) -> QImage:
    """The clip at `now` seconds, where he stops talking at `end`."""
    image = QImage(SIDE, SIDE, QImage.Format_RGB888)
    painter = QPainter(image)
    try:
        painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        _draw_backdrop(painter, now)
        is_closed = 0.2 < now < 0.32 or end + 0.7 < now < end + 0.82
        _draw_zib(painter, now, mouth, _look_at(now, end), is_closed)
        opened = (now - LEAD_SECONDS + 0.2) / 0.2
        if opened > 0:
            shown = words_shown(line, (now - LEAD_SECONDS) / max(0.1, end - LEAD_SECONDS))
            _draw_bubble(painter, *line_layout, shown, min(1.0, opened))
        _draw_credit(painter)
    finally:
        painter.end()
    return image


def _pixels(image: QImage) -> np.ndarray:
    flat = np.frombuffer(image.constBits(), np.uint8).reshape(SIDE, image.bytesPerLine())
    return flat[:, :SIDE * 3].reshape(SIDE, SIDE, 3)


def _sound_track(sound: np.ndarray, frames: int) -> np.ndarray:
    track = np.zeros(frames * OUTPUT_RATE // FPS, np.float32)
    start = int(LEAD_SECONDS * OUTPUT_RATE)
    track[start:start + len(sound)] = np.clip(sound, -1, 1)
    return track


def make(line: str, sound: np.ndarray, path: Path) -> None:
    """Write an MP4 of Zib saying `line`. `sound` is his voice at OUTPUT_RATE. Slow, so not for the window's thread."""
    sound = sound[:MAX_SECONDS * OUTPUT_RATE]
    end = LEAD_SECONDS + len(sound) / OUTPUT_RATE
    frames = math.ceil((end + TAIL_SECONDS) * FPS)
    track = _sound_track(sound, frames)
    mouths, line_layout = loudness(track, frames), lay_out(line)
    unfinished = path.with_suffix(".part")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with av.open(str(unfinished), "w", format="mp4", options={"movflags": "+faststart"}) as clip:
            video = clip.add_stream("libx264", rate=FPS, options={"crf": "19", "preset": "veryfast"})
            video.width, video.height, video.pix_fmt = SIDE, SIDE, "yuv420p"
            audio = clip.add_stream("aac", rate=OUTPUT_RATE, layout="mono")
            audio.bit_rate = 128_000
            for i in range(frames):
                image = draw_frame(line_layout, i / FPS, end, line, float(mouths[i]))
                clip.mux(video.encode(av.VideoFrame.from_ndarray(_pixels(image), format="rgb24")))
            clip.mux(video.encode())
            speech = av.AudioFrame.from_ndarray(track[None, :], format="fltp", layout="mono")
            speech.sample_rate, speech.pts, speech.time_base = OUTPUT_RATE, 0, Fraction(1, OUTPUT_RATE)
            clip.mux(audio.encode(speech))
            clip.mux(audio.encode())
        unfinished.replace(path)
    finally:
        unfinished.unlink(missing_ok=True)
