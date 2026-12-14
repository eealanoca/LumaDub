"""Native LumaDub window and local queue."""

from PyQt5.QtCore import *
from PyQt5.QtWidgets import *
from PyQt5.QtGui import *
import storage
from core import LANGUAGE_HOLD, clip_path
from speech_review import read_review
from pathlib import Path
import os, sys, subprocess as sp, signal, json, math, csv, time
from main import (
    PROJECT_ROOT,
    EXTENSIONS,
    MODES,
    output_path,
    status,
    is_ready,
    project_dir,
    project_lock,
    discover,
)

import i18n
from i18n import tr

VIOLET = "#a47aff"
WHITE = "#faf9fe"
GRAY = "#c6c5cf"
INK = "#141319"
TITLE = "Dubbing generator"
WINDOW_COLORS = {
    # Background and symbol colors for each title bar control.
    "close": ("#ff5f57", "#690d08"),
    "min": ("#ffbd2e", "#805000"),
    "max": ("#28c840", "#005a10"),
}


def violet_gradient(height_px, active=False):
    g = QLinearGradient(0, 0, 0, height_px)
    g.setColorAt(0, QColor("#8145ea" if active else "#6d30d4"))
    g.setColorAt(1, QColor("#5210b8" if active else "#3c0b91"))
    return g


def make_font(font_size=14, weight=400, spacing=0):
    f = QFont("Lato")
    f.setPixelSize(font_size)
    f.setWeight(
        {
            400: QFont.Normal,
            500: QFont.Medium,
            600: QFont.DemiBold,
            700: QFont.Bold,
            800: QFont.ExtraBold,
        }[weight]
    )
    f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


class Label(QLabel):
    def display(self, key, *args, suffix=""):
        self.key, self.args, self.suffix = key, args, suffix
        self.translate()

    def translate(self):
        self.setText(tr(self.key, *self.args) + self.suffix)


def label(text, font_size=14, weight=400, color=WHITE, spacing=0):
    l = Label()
    l.display(text)
    l.setFont(make_font(font_size, weight, spacing))
    l.setStyleSheet("background: transparent; color: " + color)
    l.setTextFormat(Qt.PlainText)
    return l


def row(widget=None, margin=0, gap=0):
    f = QHBoxLayout(widget)
    f.setContentsMargins(margin, 0, margin, 0)
    f.setSpacing(gap)
    return f


def draw(p, n, x, y, d=20, c=WHITE):
    p.save()
    p.translate(x - d / 2, y - d / 2)
    p.scale(d / 24, d / 24)
    color = QColor(c)
    p.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)

    def tr(*points):
        p.drawPolyline(QPolygonF([QPointF(a, b) for a, b in points]))

    if n == "wave":
        p.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap))
        for i, (a, b) in enumerate(
            [(10, 14), (6, 17), (3, 19), (8, 15), (10, 21), (5, 16), (10, 13)]
        ):
            p.drawLine(QPointF(1.5 + i * 3.5, a), QPointF(1.5 + i * 3.5, b))
    elif n == "plus":
        p.drawLine(5, 12, 19, 12)
        p.drawLine(12, 5, 12, 19)
    elif n == "close":
        tr((6, 6), (18, 18))
        tr((6, 18), (18, 6))
    elif n == "min":
        p.drawLine(5, 12, 19, 12)
    elif n in ("max", "restore"):
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.translate(12, 12)
        points = [(-6, -6), (3, -6), (-6, 3)] if n == "max" else [(-1, -1), (-8, -1), (-1, -8)]
        for side in (1, -1):
            p.drawPolygon(QPolygonF([QPointF(side * a, side * b) for a, b in points]))
    elif n == "folder":
        q = QPainterPath()
        q.moveTo(2, 18)
        q.lineTo(2, 6)
        q.quadTo(2, 4, 4, 4)
        q.lineTo(9, 4)
        q.lineTo(11.8, 7)
        q.lineTo(20, 7)
        q.quadTo(22, 7, 22, 9)
        q.lineTo(22, 18)
        q.quadTo(22, 20, 20, 20)
        q.lineTo(4, 20)
        q.quadTo(2, 20, 2, 18)
        p.drawPath(q)
        p.drawLine(2, 10, 22, 10)
    elif n == "script":
        p.drawRoundedRect(QRectF(4, 2.5, 16, 19), 2, 2)
        for i in range(3):
            p.drawLine(8, 8 + i * 4, 14 if i == 2 else 16, 8 + i * 4)
    elif n == "play":
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(6, 3), QPointF(20, 12), QPointF(6, 21)]))
    elif n == "stop":
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(5, 5, 14, 14), 3, 3)
    elif n == "tick":
        tr((4, 12), (9.5, 17.5), (20, 6))
    elif n == "audio":
        tr((4, 15), (4, 12))
        p.drawArc(4, 4, 16, 16, 0, 180 * 16)
        for a in [4, 16]:
            p.drawRoundedRect(QRectF(a, 12, 4, 8), 1.6, 1.6)
    elif n == "film":
        p.drawRoundedRect(QRectF(2.5, 4, 19, 16), 2, 2)
        p.drawLine(3, 8, 21, 8)
        p.drawLine(3, 16, 21, 16)
        for a in [8, 16]:
            p.drawLine(a, 4, a, 8)
            p.drawLine(a, 16, a, 20)
    elif n == "arrow":
        p.drawLine(3, 12, 21, 12)
        tr((15, 6), (21, 12), (15, 18))
    elif n == "info":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawLine(12, 11, 12, 16)
        p.drawPoint(12, 8)
    p.restore()


class Button(QAbstractButton):
    def __init__(self, text="", icon_name="", kind="flat", tip="", width_px=34, height_px=34):
        super().__init__()
        self.kind = kind
        self.icon_name = icon_name
        self.hint = tip
        self.display(text)
        self.setFixedSize(width_px, height_px)
        self.setFont(make_font(14 if kind != "action" else 15, 700))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

    def display(self, key):
        self.key = key
        self.translate()

    def translate(self):
        self.setText(tr(self.key))
        self.setAccessibleName(tr(self.hint or self.key))
        self.setToolTip(tr(self.hint))

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        hover = self.underMouse() and self.isEnabled()
        r = QRectF(1, 1, w - 2, h - 2)
        if not self.isEnabled() and self.kind != "action":
            p.setOpacity(0.44)
        p.setPen(Qt.NoPen)
        if self.kind == "control":
            background, ink = WINDOW_COLORS[self.icon_name]
            color = QColor(background)
            p.setBrush(color.darker(130) if self.isDown() else color)
            p.drawEllipse(QPointF(w / 2, h / 2), 6.5, 6.5)
            if self.parentWidget().underMouse():
                restore = self.icon_name == "max" and self.window().isMaximized()
                draw(p, "restore" if restore else self.icon_name, w / 2, h / 2, 14, ink)
            return
        col = WHITE
        if self.kind == "action":
            if self.isEnabled():
                p.setBrush(violet_gradient(h, hover and not self.isDown()))
                p.setPen(QPen(QColor(179, 124, 255, 150), 1))
            else:
                p.setBrush(QColor(255, 255, 255, 22))
                p.setPen(QPen(QColor(255, 255, 255, 30), 1))
                col = "#96959f"
            p.drawRoundedRect(r, h / 2, h / 2)
        elif self.kind == "add":
            g = QLinearGradient(0, 0, 0, h)
            g.setColorAt(0, QColor("#ffffff" if hover else "#f5f5f7"))
            g.setColorAt(1, QColor("#e3e1ed" if hover else "#c8c8d0"))
            p.setBrush(g)
            col = INK
            p.setPen(QPen(QColor(255, 255, 255, 150), 1))
            p.drawRoundedRect(r, h / 2, h / 2)
        elif self.kind in ("segment", "language") and self.isChecked():
            p.setBrush(violet_gradient(h, hover))
            p.setPen(QPen(QColor(167, 112, 255, 150), 1))
            p.drawRoundedRect(r, 8, 8)
        elif self.kind == "check":
            p.setPen(QPen(QColor(255, 255, 255, 175 if hover else 114), 1.25))
            if self.isChecked():
                p.setBrush(violet_gradient(h, hover))
                p.setPen(QPen(QColor(VIOLET), 1))
            p.drawRoundedRect(QRectF(w / 2 - 8.5, h / 2 - 8.5, 17, 17), 5, 5)
            if self.isChecked():
                draw(p, "tick", w / 2, h / 2, 16, WHITE)
            if self.hasFocus() and self.window().isActiveWindow():
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(VIOLET), 1, Qt.DotLine))
                p.drawRoundedRect(QRectF(w / 2 - 12, h / 2 - 12, 24, 24), 7, 7)
            return
        else:
            col = WHITE if hover else GRAY
            if hover or self.kind == "soft":
                p.setBrush(QColor(255, 255, 255, 38 if hover else 21))
                p.drawRoundedRect(r, 9, 9)
        if self.isDown():
            p.translate(0, 1)
        font = (
            make_font(13, 700 if self.isChecked() else 400)
            if self.kind == "segment"
            else self.font()
        )
        p.setFont(make_font(11, 800, 0.4) if self.kind == "language" else font)
        width_px = p.fontMetrics().horizontalAdvance(self.text())
        d = 18 if self.kind != "add" else 20
        x = (w - width_px - (d + 8 if self.icon_name and self.text() else 0)) / 2
        if self.icon_name:
            draw(
                p,
                self.icon_name,
                x + d / 2 if self.text() else w / 2,
                h / 2,
                d,
                VIOLET if self.kind == "soft" and self.icon_name == "wave" else col,
            )
            x += d + 8
        p.setPen(QColor(col))
        if self.text():
            p.drawText(QRectF(x - 2, 0, width_px + 4, h), Qt.AlignCenter, self.text())
        if self.hasFocus() and self.window().isActiveWindow():
            p.setPen(QPen(QColor(255, 255, 255, 190), 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 10, 10)


class Artwork(QWidget):
    """Draw the waveform at the display resolution."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(214)
        self.cache = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def render_art(self):
        w, h = self.width(), self.height()
        s = self.devicePixelRatioF()
        img = QPixmap(round(w * s), round(h * s))
        img.setDevicePixelRatio(s)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        start = max(w * 0.38, 44 + self.title_width)
        p.translate(start, 0)
        width_px = w - start
        brightness = QRadialGradient(width_px * 0.56, 109, min(190, width_px * 0.38))
        brightness.setColorAt(0, QColor(85, 12, 209, 92))
        brightness.setColorAt(0.57, QColor(64, 11, 168, 40))
        brightness.setColorAt(1, QColor(55, 5, 141, 0))
        p.fillRect(QRectF(0, 0, width_px, 214), brightness)
        for k in range(80):
            t = k / 79
            g = QLinearGradient(0, 0, width_px, 0)
            # Follow the curve and keep the endpoints silver.
            c = 0.46 + 0.17 * t
            for x, alpha, rgb in [
                (0, 0, "#c9c8d1"),
                (0.17, 48, "#d7d6de"),
                (0.30, 116, "#c7c6d1"),
                (c - 0.11, 154, "#b99afc"),
                (c - 0.045, 216, "#7d3bff"),
                (c + 0.026, 250, "#5005cc"),
                (c + 0.115, 197, "#9452ff"),
                (0.805, 121, "#c9c6d8"),
                (0.91, 105, "#dedee3"),
                (1, 0, "#dedee3"),
            ]:
                color = QColor(rgb)
                color.setAlpha(int(alpha * (0.29 + 0.71 * abs(t - 0.50) ** 1.3 * 2.45)))
                g.setColorAt(x, color)
            p.setPen(QPen(QBrush(g), 0.89 if k % 8 else 1.18))
            path = QPainterPath()
            for j in range(266):
                x = j / 265
                a = math.exp(-10.1 * (x - 0.57) ** 2)
                y = 111 + a * (
                    75 * math.sin(12.7 * x - 2.55 * t - 2.1)
                    + 17 * math.cos(24 * x + 3.9 * t - 2.5)
                    + 13 * math.sin(7.8 * x + 3 * t)
                )
                if j:
                    path.lineTo(x * width_px, y)
                else:
                    path.moveTo(x * width_px, y)
            p.drawPath(path)
        p.end()
        self.cache = img

    def resizeEvent(self, event):
        self.cache = None

    def paintEvent(self, event):
        title = tr(TITLE)
        font_size = 41
        while (
            font_size > 33
            and QFontMetrics(make_font(font_size, 700, -1.4)).horizontalAdvance(title)
            > self.width() * 0.43
        ):
            font_size -= 1
        kind = make_font(font_size, 700, -1.4)
        width_px = QFontMetrics(kind).horizontalAdvance(title)
        if getattr(self, "title_width", None) != width_px:
            self.title_width = width_px
            self.cache = None
        if self.cache is None:
            self.render_art()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.cache)
        p.setPen(QColor("#d8d8dc"))
        p.setFont(make_font(12, 700, 1.7))
        p.drawText(34, 42, tr("ENGLISH"))
        draw(p, "arrow", 120, 38, 17, VIOLET)
        p.drawText(143, 42, tr("SPANISH"))
        p.setFont(kind)
        p.setPen(QColor(WHITE))
        p.drawText(32, 97, title)
        p.setFont(make_font(15, 400))
        p.setPen(QColor("#e0e0e3"))
        p.drawText(34, 127, tr("Drop one or more videos here."))


def open_file(path):
    env = os.environ.copy()
    for k in [
        "LD_LIBRARY_PATH",
        "PYTHONPATH",
        "PYTHONHOME",
        "QT_PLUGIN_PATH",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
        "APPDIR",
        "APPIMAGE",
    ]:
        env.pop(k, None)
    for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        if env.get("LUMADUB_PREVIOUS_" + key):
            env[key] = env["LUMADUB_PREVIOUS_" + key]
        else:
            env.pop(key, None)
    env["PATH"] = env.get("LUMADUB_PATH", env["PATH"])
    sp.Popen(
        ["xdg-open", str(path)],
        env=env,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        start_new_session=True,
    )


def duration(path):
    from core import length

    try:
        t = round(length(path))
        return f"{t//3600:d}:{t//60%60:02}:{t%60:02}"
    except Exception:
        return "—"


def review_rows(script):
    """Keep machine speech checks separate from the editable script and its checksum."""
    with script.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(storage.records(stream))
    base = script.parent / ".lumadub"
    notes = read_review(base)
    for item in rows:
        flags = (item.get("review") or "").split(", ")
        item["hold"] = LANGUAGE_HOLD in flags
        if notes:
            name = clip_path(base, float(item["start_s"]), item["spanish"]).name
            note = notes.get(name)
            if note and not note["resolved"]:
                item["speech"] = note["issue"]
                item["heard"] = note.get("heard", "")
                flags.append(note["issue"])
        item["priority"] = any(
            flag.startswith("Check ")
            or flag
            in (
                LANGUAGE_HOLD,
                "Possible language switch",
                "Fission / fusion",
                "Language",
                "Uncertain speech",
                "Unrecognized speech",
                "Long take",
            )
            for flag in flags
        )
    return rows


class QueueItem(QWidget):
    def __init__(self, window, video):
        super().__init__()
        self.v = window
        self.video = video
        self.dir = project_dir(video)
        self.duration_s = duration(video)
        self.fraction = 0
        self.setFixedHeight(74)
        l = row(self, 9, 5)
        self.check = Button(kind="check", tip="Select this video")
        self.check.setCheckable(True)
        self.check.toggled.connect(window.summary)
        self.check.clicked.connect(window.manual_selection)
        l.addWidget(self.check)
        l.addSpacing(42)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.setContentsMargins(0, 15, 0, 15)
        self.name = QLabel(video.stem)
        self.name.setFont(make_font(16, 700))
        self.name.setStyleSheet("color:#f8f8fa;background:transparent")
        self.name.setTextFormat(Qt.PlainText)
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.name.setToolTip(str(video))
        self.detail = label(
            self.duration_s + "    ·    " + video.suffix[1:].upper(), 13, 400, "#b9b9be"
        )
        heading.addWidget(self.name)
        heading.addWidget(self.detail)
        l.addLayout(heading, 1)
        self.msg = label("", 13, 700, "#e5e5e8")
        self.msg.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        l.addWidget(self.msg)
        l.addSpacing(11)
        self.script = Button(icon_name="script", tip="Review and edit the script")
        self.play = Button(icon_name="play", tip="Play audio")
        self.open = Button(icon_name="folder", tip="Open this video’s folder")
        self.remove_item = Button(icon_name="close", tip="Remove from list and keep files")
        for b in (self.script, self.play, self.open, self.remove_item):
            l.addWidget(b)
        self.play.clicked.connect(lambda: open_file(output_path(self.dir, window.mode())))
        self.open.clicked.connect(
            lambda: open_file(self.dir if self.dir.exists() else self.video.parent)
        )
        self.script.clicked.connect(self.edit)
        self.remove_item.clicked.connect(lambda: window.remove_item(self))
        self.refresh()

    def editable_script(self):
        script = storage.script_path(self.dir)
        if self.v.mode() == "preview" and not script.exists():
            return storage.script_path(storage.preview_dir(self.dir))
        return script

    def edit(self):
        try:
            with project_lock(self.dir):
                d = Editor(self.editable_script(), self.v)
                if d.exec_():
                    self.refresh()
        except Exception as e:
            QMessageBox.warning(self, tr("Script"), i18n.error(e))

    def refresh(self):
        m = self.v.mode()
        res = status(self.dir, m)
        script = self.editable_script()
        if script.exists() and res != "Script changed":
            try:
                rows = review_rows(script)
                if any(r["hold"] for r in rows):
                    res = "Check language"
                elif res and any(r["priority"] for r in rows):
                    res = "Review script"
            except (OSError, UnicodeError, csv.Error, ValueError, KeyError):
                res = "Unverified"
        self.msg.display(res or "Pending")
        self.msg.setProperty("error", "")
        self.msg.setToolTip("")
        self.check.setChecked(not is_ready(self.dir, m))
        self.script.setEnabled(script.exists())
        self.play.setEnabled(m != "script" and output_path(self.dir, m).exists())
        self.fraction = 0
        self.update()

    def resizeEvent(self, event):
        m = self.name.fontMetrics()
        self.name.setText(m.elidedText(self.video.stem, Qt.ElideMiddle, self.name.width() - 2))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(255, 255, 255, 26))
        p.drawLine(14, 73, self.width() - 14, 73)
        p.setPen(QPen(QColor(255, 255, 255, 24), 1))
        p.setBrush(QColor(255, 255, 255, 16))
        p.drawRoundedRect(QRectF(48, 19, 36, 36), 11, 11)
        draw(p, "film", 66, 37, 22, "#dedee1")
        if self.fraction:
            p.setPen(QPen(QColor(VIOLET), 2))
            p.drawLine(14, 72, 14 + int((self.width() - 28) * self.fraction), 72)


class EditableText(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        editor = QPlainTextEdit(parent)
        editor.setTabChangesFocus(True)
        editor.setStyleSheet("background:#18151f;color:white;border:1px solid #8f55f9;padding:3px")
        return editor

    def setEditorData(self, editor, index):
        editor.setPlainText(index.data(Qt.EditRole) or "")

    def setModelData(self, editor, model, index):
        model.setData(index, " ".join(editor.toPlainText().split()), Qt.EditRole)


class Editor(QDialog):
    def __init__(self, media, v):
        super().__init__(v)
        self.p = media
        self.setWindowTitle(tr("Review script"))
        self.resize(910, 560)
        self.setStyleSheet(
            "QDialog {background:qlineargradient(x1:0,y1:0,x2:0.3,y2:1,stop:0 #252529,stop:1 #040405)}"
            "QTableWidget,QLineEdit {background:#101013;color:white;border:1px solid #39393d;"
            "border-radius:8px;selection-background-color:#481396;selection-color:white}"
            "QLineEdit {padding:8px} QLineEdit:focus {border:1px solid #8d56ec}"
            "QHeaderView::section {background:#26262c;color:white;padding:6px;border:0px}"
            "QTableWidget::indicator {width:14px;height:14px}"
            "QTableWidget::indicator:unchecked {border:1px solid #b69ae8;border-radius:4px;background:#282033}"
            "QTableWidget::indicator:checked {border:1px solid #dfd1ff;border-radius:4px;background:#8952e8}"
            "QTableWidget {gridline-color:#2d2c32} QTableWidget QPlainTextEdit,QTextEdit {background:#17151e;color:white}"
        )
        self.rows = review_rows(self.p)
        held = sum(r["hold"] for r in self.rows)
        box = QVBoxLayout(self)
        box.setContentsMargins(19, 16, 19, 18)
        box.setSpacing(12)
        box.addWidget(label("Review script", 22, 700))
        box.addWidget(
            label(
                "Double-click the Spanish text to edit it. Save the script and regenerate the track.",
                14,
                400,
                GRAY,
            )
        )
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search the transcript, translation or notes"))
        search_bar = row(None, 0, 12)
        search_bar.addWidget(self.search, 1)
        self.scope = QComboBox()
        self.scope.setStyleSheet(
            "QComboBox {padding:7px 14px;background:#352452;border-radius:8px;color:white}"
        )
        self.scope.addItem(tr("All rows ({})", len(self.rows)))
        self.scope.addItem(tr("Needs review ({})", sum(r["priority"] for r in self.rows)))
        if held:
            self.scope.addItem(tr("Confirm language ({})", held))
            self.scope.setCurrentIndex(2)
        search_bar.addWidget(self.scope)
        box.addLayout(search_bar)
        if held:
            box.addWidget(
                label(
                    "Check the original audio. Edit the Spanish text or tick the box to approve each line.",
                    13,
                    500,
                    "#cfadff",
                )
            )
        self.tab = QTableWidget(len(self.rows), 4)
        self.tab.setItemDelegateForColumn(2, EditableText(self.tab))
        self.tab.setHorizontalHeaderLabels(
            [tr(t) for t in ("Start", "Original transcript", "Spanish · editable", "Review")]
        )
        self.tab.verticalHeader().setVisible(False)
        self.tab.verticalHeader().setDefaultSectionSize(106)
        self.tab.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        for i, r in enumerate(self.rows):
            for j, key in enumerate(["start_s", "original", "spanish", "review"]):
                t = r.get(key, "") or ""
                if j == 0:
                    a = int(float(t))
                    t = f"{a//3600}:{a//60%60:02}:{a%60:02}"
                if j == 3:
                    t = ", ".join(tr(a) for a in [r.get("speech"), *t.split(", ")] if a)
                item = QTableWidgetItem(t)
                item.setToolTip(
                    t + ("\n" + tr("Heard · {}", r["heard"]) if j == 3 and r.get("heard") else "")
                )
                if j != 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setForeground(QColor("#c9c9cd"))
                if j == 3 and r["priority"]:
                    item.setForeground(QColor("#cfadff"))
                    if r["hold"]:
                        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                        item.setCheckState(Qt.Unchecked)
                self.tab.setItem(i, j, item)
        self.tab.setColumnWidth(0, 74)
        self.tab.setColumnWidth(3, 165)
        for j in (1, 2):
            self.tab.horizontalHeader().setSectionResizeMode(j, QHeaderView.Stretch)
        self.search.textChanged.connect(self.filter_rows)
        self.scope.currentIndexChanged.connect(lambda: self.filter_rows(self.search.text()))
        self.filter_rows("")
        box.addWidget(self.tab)
        l = row(None, 0, 9)
        l.addStretch()
        back = Button("Cancel", kind="soft", width_px=110)
        back.clicked.connect(self.reject)
        l.addWidget(back)
        ok = Button("Save script", kind="action", width_px=158, height_px=38)
        ok.clicked.connect(self.save)
        l.addWidget(ok)
        box.addLayout(l)

    def filter_rows(self, text):
        scope = self.scope.currentIndex()
        for i, r in enumerate(self.rows):
            hidden = (scope == 1 and not r["priority"]) or (scope == 2 and not r["hold"])
            self.tab.setRowHidden(
                i,
                hidden
                or not any(
                    text.casefold() in self.tab.item(i, j).text().casefold() for j in range(4)
                ),
            )

    def save(self):
        from translation import save

        data = []
        for i, r in enumerate(self.rows):
            es = self.tab.item(i, 2).text().strip()
            if not es:
                QMessageBox.warning(
                    self, tr("Missing text"), tr("Enter a translation for row {}.", i + 1)
                )
                return
            flags = r.get("review", "") if es == r["spanish"] else ""
            if r["hold"] and self.tab.item(i, 3).checkState() == Qt.Checked:
                flags = ", ".join(flag for flag in flags.split(", ") if flag != LANGUAGE_HOLD)
            data.append(
                [
                    r["start_s"],
                    r["end_s"],
                    es,
                    r.get("original", ""),
                    flags,
                ]
            )
        try:
            if any(
                d[2] != r["spanish"] or d[4] != r.get("review", "") for d, r in zip(data, self.rows)
            ):
                save(data, self.p)
        except OSError as e:
            QMessageBox.warning(self, tr("Could not save"), i18n.error(e))
            return
        self.accept()


class TitleBar(QWidget):
    def __init__(self, v):
        super().__init__()
        self.v = v
        self.setFixedHeight(50)
        self.ref = None
        l = row(self, 14, 1)
        controls = QWidget()
        controls.setAttribute(Qt.WA_Hover)
        controls.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        buttons = row(controls, 0, 1)
        for ico, tip, fn in [
            ("close", "Close", v.close),
            ("min", "Minimize", v.showMinimized),
            ("max", "Maximize or restore", v.toggle_maximized),
        ]:
            b = Button("", ico, "control", tip, 21, 26)
            b.clicked.connect(fn)
            buttons.addWidget(b)
        l.addWidget(controls)
        l.addStretch()
        frame = QFrame()
        frame.setFixedHeight(29)
        frame.setStyleSheet("QFrame {background:rgba(2,2,5,124);border-radius:10px}")
        group = row(frame, 2, 0)
        v.languages = QButtonGroup(v)
        for idx, lang in enumerate(i18n.LANGUAGES):
            b = Button(
                lang.upper(),
                kind="language",
                tip=("English", "Spanish")[idx],
                width_px=36,
                height_px=25,
            )
            b.setCheckable(True)
            b.setChecked(lang == i18n.current)
            b.clicked.connect(lambda checked, code=lang: v.set_language(code))
            v.languages.addButton(b, idx)
            group.addWidget(b)
        l.addWidget(frame)
        l.addSpacing(9)
        b = Button(icon_name="folder", tip="Open projects folder")
        b.clicked.connect(lambda: open_file(PROJECT_ROOT))
        l.addWidget(b)
        b = Button(icon_name="info", tip="About LumaDub")
        b.clicked.connect(v.about)
        l.addWidget(b)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        draw(p, "wave", self.width() / 2 - 42, 25, 22, VIOLET)
        p.setFont(make_font(16, 800))
        p.setPen(QColor(WHITE))
        p.drawText(QRectF(13, 0, self.width(), 50), Qt.AlignCenter, "LumaDub")
        p.setPen(QColor(255, 255, 255, 22))
        p.drawLine(0, 49, self.width(), 49)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.v.isMaximized():
            if not self.v.windowHandle().startSystemMove():
                self.ref = e.globalPos() - self.v.pos()

    def mouseMoveEvent(self, e):
        if self.ref is not None:
            self.v.move(e.globalPos() - self.ref)

    def mouseReleaseEvent(self, e):
        self.ref = None

    def mouseDoubleClickEvent(self, e):
        self.v.toggle_maximized()


class Panel(QWidget):
    def __init__(self, radius=14, tint=25):
        super().__init__()
        self.radius = radius
        self.tint = tint

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(255, 255, 255, self.tint))
        p.setPen(QPen(QColor(255, 255, 255, 35), 1))
        p.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius
        )


class Window(QWidget):
    def __init__(self, files=()):
        super().__init__()
        self.setWindowTitle("LumaDub · " + tr(TITLE))
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setMinimumSize(765, 614)
        height_px = (
            731
            if QApplication.platformName() == "offscreen"
            else min(731, max(614, QApplication.primaryScreen().availableGeometry().height() - 36))
        )
        self.resize(905, height_px)
        self.manual = False
        self.items = []
        self.pending = []
        self.active = None
        self.proc = None
        self.cancelled = False
        self.hovered = False
        self.timer = QTimer(self)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.read_progress)
        self.setStyleSheet(
            "QToolTip{background:#242426; color:#eee; border:1px solid #515156; padding:5px} QScrollArea {background:transparent;border:none} QScrollBar:vertical{background:transparent;width:7px} QScrollBar::handle:vertical{background:#828286;min-height:22px;border-radius:3px} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0} QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent}"
        )
        box_layout = QVBoxLayout(self)
        box_layout.setSpacing(0)
        box_layout.setContentsMargins(1, 1, 1, 1)
        box_layout.addWidget(TitleBar(self))
        area = QWidget()
        area.setFixedHeight(214)
        self.artwork = Artwork()
        h = row(area)
        h.addWidget(self.artwork)
        self.choose = Button("Add videos", "plus", "add", "Choose files  ·  Ctrl + O", 160, 42)
        self.choose.setParent(area)
        self.choose.move(32, 152)
        self.choose.clicked.connect(self.select_files)
        box_layout.addWidget(area)
        middle = QVBoxLayout()
        middle.setSpacing(0)
        middle.setContentsMargins(28, 0, 28, 0)
        panel = Panel(15, 19)
        panel.setFixedHeight(69)
        line = row(panel, 14, 8)
        icon = Button(
            icon_name="wave", kind="soft", tip="Voice A profile", width_px=38, height_px=38
        )
        icon.clicked.connect(self.about)
        line.addWidget(icon)
        voice = QVBoxLayout()
        voice.setSpacing(1)
        voice.setContentsMargins(3, 0, 10, 0)
        voice.addWidget(label("A · Balanced", 15, 700))
        voice.addWidget(label("MP3  ·  48 kHz  ·  192 kb/s", 12, 400, GRAY))
        sub = QVBoxLayout()
        sub.addStretch()
        sub.addLayout(voice)
        sub.addStretch()
        line.addLayout(sub)
        line.addStretch()
        frame = QFrame()
        frame.setFixedHeight(39)
        frame.setStyleSheet("QFrame {background:rgba(0,0,0,117);border-radius:11px}")
        modes = row(frame, 3, 0)
        self.group = QButtonGroup(self)
        for i, (label_text, w) in enumerate(
            [("Full dub", 145), ("45 s preview", 131), ("Script only", 100)]
        ):
            b = Button(label_text, kind="segment", width_px=w, height_px=33)
            b.setCheckable(True)
            b.setChecked(i == 0)
            self.group.addButton(b, i)
            modes.addWidget(b)
        self.group.buttonClicked.connect(self.switch)
        line.addWidget(frame)
        middle.addWidget(panel)
        middle.addSpacing(16)
        header = row(None, 5, 7)
        header.addWidget(label("Videos", 19, 700))
        self.counter = label("", 15, 400, GRAY)
        header.addWidget(self.counter)
        header.addStretch()
        self.select_all = Button("Select all", width_px=149, height_px=34)
        self.select_all.clicked.connect(self.toggle_all)
        header.addWidget(self.select_all)
        middle.addLayout(header)
        middle.addSpacing(6)
        block = Panel(15, 10)
        inner = QVBoxLayout(block)
        inner.setContentsMargins(2, 1, 2, 1)
        inner.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        wrap = QWidget()
        wrap.setStyleSheet("background:transparent")
        self.entries = QVBoxLayout(wrap)
        self.entries.setSpacing(0)
        self.entries.setContentsMargins(0, 0, 0, 0)
        self.empty = label("Add a video to get started", 15, 400, GRAY)
        self.empty.setAlignment(Qt.AlignCenter)
        self.entries.addWidget(self.empty, 1)
        self.entries.addStretch()
        scroll.setWidget(wrap)
        scroll.viewport().setStyleSheet("background:transparent")
        inner.addWidget(scroll)
        middle.addWidget(block, 1)
        box_layout.addLayout(middle, 1)
        footer = row(None, 30, 9)
        self.message = label("Everything runs on this device", 14, 400, GRAY)
        self.message.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        footer.addWidget(self.message, 1)
        self.generate = Button("Generate audio", "wave", "action", width_px=200, height_px=46)
        self.generate.clicked.connect(self.action)
        footer.addWidget(self.generate)
        box_layout.addSpacing(20)
        box_layout.addLayout(footer)
        box_layout.addSpacing(21)
        self.grip = QSizeGrip(self)
        self.grip.resize(16, 16)
        self.grip.setStyleSheet("background:transparent")
        QShortcut(QKeySequence.Open, self, activated=self.select_files)
        QShortcut(QKeySequence.Close, self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.generate.click)
        self.place(files or discover())
        self.summary()

    def resizeEvent(self, event):
        if hasattr(self, "grip"):
            self.grip.move(self.width() - 21, self.height() - 22)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        g = QLinearGradient(0, 0, self.width() * 0.3, self.height())
        for x, rgb in [
            (0, (57, 57, 62, 239)),
            (0.32, (31, 31, 35, 242)),
            (0.69, (12, 12, 15, 246)),
            (1, (0, 0, 0, 250)),
        ]:
            g.setColorAt(x, QColor(*rgb))
        p.setBrush(g)
        p.setPen(QPen(QColor(255, 255, 255, 68), 1.1))
        radius = 0 if self.isMaximized() else 22
        p.drawRoundedRect(r, radius, radius)
        if self.hovered:
            p.setBrush(QColor(85, 16, 195, 48))
            p.setPen(QPen(QColor(VIOLET), 2, Qt.DashLine))
            p.drawRoundedRect(r.adjusted(9, 9, -9, -9), 16, 16)

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def set_language(self, code):
        try:
            i18n.switch(code, save=True)
        except OSError as e:
            QMessageBox.warning(self, tr("Could not save"), i18n.error(e))
        translate_qt(QApplication.instance())
        self.setWindowTitle("LumaDub · " + tr(TITLE))
        for obj in self.findChildren(Button) + self.findChildren(Label):
            obj.translate()
        for r in self.items:
            r.msg.setToolTip(i18n.error(r.msg.property("error") or ""))
        self.artwork.update()
        self.update()

    def about(self):
        QMessageBox.information(self, "LumaDub", tr(i18n.ABOUT))

    def mode(self):
        return MODES[self.group.checkedId()]

    def manual_selection(self):
        self.manual = True

    def switch(self, *args):
        for r in self.items:
            selected = r.check.isChecked()
            r.refresh()
            if self.manual:
                r.check.setChecked(selected)
        self.summary()

    def select_files(self):
        if self.active:
            return
        dialog = QFileDialog(
            self,
            tr("Choose files"),
            str(PROJECT_ROOT),
            tr("Audio and video")
            + " ("
            + " ".join("*" + k for k in sorted(EXTENSIONS))
            + ");;"
            + tr("All files")
            + " (*)",
        )
        dialog.setOption(QFileDialog.DontUseNativeDialog)
        dialog.setFileMode(QFileDialog.ExistingFiles)
        if dialog.exec_():
            self.place(dialog.selectedFiles(), True)

    def place(self, files, select_files=False):
        if select_files:
            self.manual = True
        for name in files:
            video = Path(name).resolve()
            if video.suffix.lower() not in EXTENSIONS or not video.is_file():
                continue
            try:
                r = next((a for a in self.items if a.video.stem == video.stem), None)
                if r:
                    if r.video != video and not video.samefile(r.video):
                        from main import checksum

                        if video.stat().st_size != r.video.stat().st_size or checksum(
                            video
                        ) != checksum(r.video):
                            raise ValueError(
                                "A different video has this name. Rename one of the videos."
                            )
                    if select_files:
                        r.check.setChecked(True)
                    continue
                r = QueueItem(self, video)
            except ValueError as e:
                QMessageBox.warning(self, tr("Could not add video"), i18n.error(e))
                continue
            self.items.append(r)
            self.entries.insertWidget(self.entries.count() - 1, r)
            if select_files:
                r.check.setChecked(True)
        self.summary()

    def remove_item(self, r):
        self.items.remove(r)
        self.entries.removeWidget(r)
        r.deleteLater()
        self.summary()

    def toggle_all(self):
        self.manual = True
        val = not all(r.check.isChecked() for r in self.items)
        for r in self.items:
            r.check.setChecked(val)

    def summary(self):
        if not hasattr(self, "generate") or self.active:
            return
        n = len(self.items)
        m = sum(r.check.isChecked() for r in self.items)
        self.counter.display(str(n) if n else "")
        self.empty.setVisible(not n)
        self.select_all.display("Deselect all" if n == m else "Select all")
        self.select_all.setVisible(n > 0)
        self.generate.setEnabled(m > 0)
        self.generate.icon_name = "wave" if self.mode() != "script" else "script"
        names = {
            "full": ("Generate audio", "Generate audio"),
            "script": ("Create script", "Create scripts"),
            "preview": ("Create preview", "Create previews"),
        }
        self.generate.display(names[self.mode()][m > 1])
        if m:
            self.message.display(
                (
                    "{} video selected    ·    On-device processing"
                    if m == 1
                    else "{} videos selected    ·    On-device processing"
                ),
                m,
            )
        else:
            self.message.display(
                "Select a video to run it again" if n else "Everything runs on this device"
            )

    def action(self):
        if self.active:
            self.stop()
            return
        self.pending = [r for r in self.items if r.check.isChecked()]
        if not self.pending:
            return
        self.manual = False
        self.total = len(self.pending)
        self.failures = []
        self.held = []
        self.cancelled = False
        for b in self.group.buttons() + [self.choose, self.select_all]:
            b.setEnabled(False)
        for r in self.items:
            for b in [r.check, r.remove_item, r.script]:
                b.setEnabled(False)
        self.generate.icon_name = "stop"
        self.generate.display("Stop")
        self.next_item()

    def next_item(self):
        if self.cancelled or not self.pending:
            self.active = None
            for b in self.group.buttons() + [self.choose, self.select_all]:
                b.setEnabled(True)
            for r in self.items:
                r.check.setEnabled(True)
                r.remove_item.setEnabled(True)
                r.script.setEnabled(r.editable_script().exists())
            self.summary()
            if self.cancelled:
                self.message.display("Stopped. Run again to resume.")
            elif self.failures:
                self.message.display("Check the videos marked with an error.")
                QMessageBox.warning(
                    self,
                    tr("Some videos could not be processed"),
                    "\n\n".join(f"{name}\n{i18n.error(reason)}" for name, reason in self.failures),
                )
            elif self.held:
                self.message.display("Review the marked scripts, then generate audio again.")
            else:
                self.message.display("Done. Open each video’s folder to see the result.")
            return
        r = self.pending.pop(0)
        self.active = r
        r.msg.display("Preparing…")
        self.error = ""
        self.review_message = ""
        self.message.display(
            "Video {} of {}   ·   {}", self.total - len(self.pending), self.total, r.video.stem[:37]
        )
        self.proc = sp.Popen(
            [
                sys.executable,
                "-u",
                str(Path(__file__).with_name("main.py")),
                # Use English for worker messages and localize them in the window.
                "--lang",
                "en",
                "--process",
                "--regenerate",
                "--mode",
                self.mode(),
                str(r.video),
            ],
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            start_new_session=True,
        )
        os.set_blocking(self.proc.stdout.fileno(), False)
        self.buffer = b""
        self.timer.start()

    def read_progress(self):
        r = self.active
        end = self.proc.poll()
        self.buffer += self.proc.stdout.read() or b""
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            try:
                step, i, n, m = json.loads(line)
            except (TypeError, ValueError):
                continue
            if step == "Check language":
                self.review_message = m
                continue
            if step == "Error":
                self.error = m
                continue
            if n:
                t = min(1, i / n)
                r.msg.display(step, suffix=f"   {round(100*t)} %")
                r.fraction = t
                r.update()
        if end is None:
            return
        self.timer.stop()
        self.proc.stdout.close()
        self.proc = None
        r.fraction = 0
        if self.cancelled:
            r.msg.display("Stopped")
        elif self.review_message:
            self.held.append(r.video.name)
            r.msg.display("Check language")
            r.msg.setToolTip(i18n.error(self.review_message))
        elif end or not is_ready(r.dir, self.mode()):
            reason = self.error or "Processing stopped. Check free disk space and try again."
            r.msg.display("Error")
            r.msg.setProperty("error", reason)
            r.msg.setToolTip(i18n.error(reason))
            self.failures.append((r.video.name, reason))
        else:
            r.video = r.dir / r.video.name
            r.refresh()
            r.check.setChecked(False)
            r.script.setEnabled(False)
        r.update()
        self.next_item()

    def stop(self):
        self.cancelled = True
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    def closeEvent(self, e):
        if self.active:
            if (
                QMessageBox.question(
                    self,
                    tr("Stop processing"),
                    tr("Stop processing and quit? Completed segments will be kept."),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                e.ignore()
                return
            self.stop()
            if self.proc:
                self.proc.wait(timeout=8)
        e.accept()

    def dragEnterEvent(self, e):
        if not self.active and any(
            Path(u.toLocalFile()).suffix.lower() in EXTENSIONS for u in e.mimeData().urls()
        ):
            self.hovered = True
            self.update()
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.hovered = False
        self.update()

    def dropEvent(self, e):
        self.hovered = False
        self.update()
        if not self.active:
            self.place([u.toLocalFile() for u in e.mimeData().urls()], True)
            e.acceptProposedAction()


def translate_qt(app):
    if getattr(app, "translator", None) is not None:
        app.removeTranslator(app.translator)
        app.translator = None
    QLocale.setDefault(QLocale(i18n.current))
    if i18n.current == "es":
        app.translator = QTranslator()
        if app.translator.load(str(Path(__file__).resolve().parents[1] / "qtbase_es.qm")):
            app.installTranslator(app.translator)


def dark_palette():
    """Keep native dialogs and menus consistent with the window."""
    colors = QPalette()
    for role, color in {
        QPalette.Window: "#1a1a1e",
        QPalette.WindowText: WHITE,
        QPalette.Base: "#0b0b0e",
        QPalette.AlternateBase: "#131316",
        QPalette.Text: WHITE,
        QPalette.PlaceholderText: "#a7a6b1",
        QPalette.Button: "#2c2c31",
        QPalette.ButtonText: WHITE,
        QPalette.Highlight: "#51199f",
        QPalette.HighlightedText: "#ffffff",
        QPalette.ToolTipBase: "#151519",
        QPalette.ToolTipText: WHITE,
        QPalette.Link: VIOLET,
        QPalette.LinkVisited: "#bc9eff",
        QPalette.Mid: "#29292e",
        QPalette.Light: "#48484e",
        QPalette.Dark: "#08080a",
    }.items():
        colors.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.ButtonText, QPalette.Text):
        colors.setColor(QPalette.Disabled, role, QColor("#96959f"))
    return colors


def application():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(["LumaDub"])
    translate_qt(app)
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setApplicationName("LumaDub")
    app.setApplicationVersion("1.4.0")
    base = Path(__file__).resolve().parent.parent
    for f in (base / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))
    app.setWindowIcon(
        QIcon(
            str(
                base / "lumadub.png"
                if (base / "lumadub.png").exists()
                else base.parent.parent / "lumadub.png"
            )
        )
    )
    app.setFont(make_font())
    return app


def launch(args):
    app = application()
    v = Window(args.videos)
    v.group.button(MODES.index(args.mode)).click()
    v.show()
    if args.screenshot:
        from PyQt5.QtTest import QTest

        QTest.qWait(270)
        assert v.grab().save(args.screenshot)
        v.close()
        return 0
    return app.exec_()
