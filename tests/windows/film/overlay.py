"""Her boxes over a video, for the film.

Windows leaves them out of every picture of the screen, so that she never reads her own labels. No camera sees them either. Let into
the picture for the film, their corners were read as an "L" and boxed again, and she was busy with herself. So they stay out, as on a
person's computer; what she draws is put down as it is drawn, with the time, and laid over the recording afterwards at that time.
"""

import pickle
import re
import subprocess
import time
import zlib

from PySide6.QtCore import QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QImage, QPainter, QPicture, QRegion
from PySide6.QtWidgets import QApplication, QWidget

EVERY_MS = 40
LARGE = 0.25            # of the screen: a window this large is a clear sheet of hers, and hides nothing


class Recorder(QObject):
    """``sheet()`` gives the window to put down, or None."""

    def __init__(self, parent, path, sheet):
        super().__init__(parent)
        self.sheet, self.file, self.last = sheet, open(path, "wb"), None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.put_down)
        self.timer.start(EVERY_MS)

    def put_down(self):
        sheet, drawn, hides, place = self.sheet(), b"", [], (0, 0)
        if sheet is not None and sheet.isVisible():
            picture = QPicture()
            painter = QPainter(picture)
            sheet.render(painter, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
            painter.end()
            drawn, place = bytes(picture.data()), (sheet.x(), sheet.y())
            most = LARGE * sheet.width() * sheet.height()
            hides = [one.geometry().getRect() for one in QApplication.topLevelWidgets() if one is not sheet and one.isVisible() and one.width() * one.height() < most]
        if (drawn, hides) != self.last:
            self.last = (drawn, hides)
            one = zlib.compress(pickle.dumps((time.time(), place, hides, drawn)), 1)
            self.file.write(len(one).to_bytes(4, "little") + one)
            self.file.flush()


def entries(path):
    with open(path, "rb") as file:
        while len(head := file.read(4)) == 4:
            one = file.read(int.from_bytes(head, "little"))
            if len(one) < int.from_bytes(head, "little"):
                return                          # she was stopped while she wrote it
            yield pickle.loads(zlib.decompress(one))


def layer(entry, size):
    """One moment of it as a clear picture, without what lay under her windows."""
    _, place, hides, drawn = entry
    if not drawn:
        return None
    image = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    picture = QPicture()
    picture.setData(drawn)
    painter = QPainter(image)
    clip = QRegion(QRect(0, 0, *size))
    for box in hides:
        clip -= QRegion(QRect(*box))
    painter.setClipRegion(clip)
    painter.drawPicture(QPoint(*place), picture)
    painter.end()
    return image


def began_at(log):
    """When the camera took its first picture, by the clock: ffmpeg says so of a screen."""
    return float(re.search(r"start: (\d{9,}\.\d+)", log)[1])


def lay_over(ffmpeg, film, began, path, out, fps, size=(1920, 1080), crf="23"):
    """The recording with the layer on it. Gives back how many pictures had something laid over them."""
    wide, high = size
    reads = subprocess.Popen([ffmpeg, "-loglevel", "error", "-i", str(film), "-vf", f"fps={fps}", "-f", "rawvideo", "-pix_fmt", "bgra", "-"], stdout=subprocess.PIPE, bufsize=wide * high * 8)
    writes = subprocess.Popen([ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{wide}x{high}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                               "-crf", str(crf), "-g", "60", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    coming = entries(path)
    following, now, n, laid = next(coming, None), None, 0, 0
    frame = bytearray(wide * high * 4)
    while reads.stdout.readinto(frame) == len(frame):
        at, newest = began + n / float(fps), None
        while following is not None and following[0] <= at:
            newest, following = following, next(coming, None)
        if newest is not None:
            now = layer(newest, size)
        if now is not None:
            image = QImage(frame, wide, high, wide * 4, QImage.Format.Format_RGB32)
            painter = QPainter(image)
            painter.drawImage(0, 0, now)
            painter.end()
            writes.stdin.write(image.constBits())
            laid += 1
        else:
            writes.stdin.write(frame)
        n += 1
    writes.stdin.close()
    if writes.wait() or reads.wait():
        raise RuntimeError("the film could not be written")
    return laid
