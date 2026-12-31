from pathlib import Path
import time
import desk_diagnostics as diagnostics
from functools import partial
from hashlib import sha256

from PySide6.QtCore import QObject, QPointF, QRunnable, QThreadPool, QTimer, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QIntValidator, QPalette, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QApplication, QListWidget, QListView, QMenu, QMessageBox, QStyledItemDelegate, QPushButton, QScrollArea, QSizeGrip, QStyle, QSizePolicy, QStyleOptionViewItem, QStyleOptionToolButton, QStylePainter, QSlider, QTabBar, QToolButton, QVBoxLayout, QWidget,
)

import uttu
import character_assets
import voice


VIDEO_SUFFIXES = {".mp4", ".webm", ".m4v", ".ogv"}


def variant_icon(path):
    source = QPixmap(str(path))
    if source.isNull():
        return QIcon()
    diameter = 56
    source = source.scaled(diameter, diameter, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation)
    portrait = QPixmap(diameter, diameter)
    portrait.fill(Qt.GlobalColor.transparent)
    painter = QPainter(portrait)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    circle = QPainterPath()
    circle.addEllipse(0, 0, diameter, diameter)
    painter.setClipPath(circle)
    painter.drawPixmap((diameter - source.width()) // 2, (diameter - source.height()) // 2, source)
    painter.end()
    return QIcon(portrait)


def is_video_wallpaper(path):
    return Path(path).suffix.casefold() in VIDEO_SUFFIXES


class ResourceGroupDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(max(40, size.height()))
        return size

    def paint(self, painter, option, index):
        option = QStyleOptionViewItem(option)
        option.state &= ~QStyle.StateFlag.State_HasFocus
        super().paint(painter, option, index)
        if index.row() == self.parent().parent_combo.currentIndex():
            rect = option.rect
            painter.fillRect(rect.left(), rect.bottom()-1, rect.width(), 2, QColor("#df6931"))


# QTimer accepts a signed 32-bit interval in milliseconds.
MAX_ROTATION_MINUTES = (2**31 - 1) // 60_000


class RotationMinutesValidator(QIntValidator):
    def validate(self, text, pos):
        if text and (not text.isascii() or not text.isdecimal() or text.startswith("0")
                     or len(text) > len(str(self.top())) or int(text) > self.top()):
            return self.State.Invalid, text, pos
        return super().validate(text, pos)


class RotationMinutesEdit(QLineEdit):
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Finish this field without activating the dialog's default button.
            event.accept()
            if self.hasAcceptableInput():
                self.clearFocus()
            else:
                self.selectAll()
            return
        super().keyPressEvent(event)


class PanelCombo(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        view = QListView(self)
        view.parent_combo = self
        self.setView(view)
        self.setItemDelegate(ResourceGroupDelegate(view))
        self.setStyleSheet("""
            QComboBox { border-radius:6px; padding-right:24px; }
            QComboBox::drop-down, QComboBox::down-arrow { width:0; height:0; border:0; image:none; background:transparent; }
            QComboBox QFrame { border:0; border-radius:0; background:#1d1d1c; }
            QListView { border:0; border-radius:0; padding:0; outline:0; background:#1d1d1c;
                selection-background-color:#302a24; selection-color:#f4ead9; }
            QListView::item { padding:0 12px; margin:0; border:0; border-radius:0; }
        """)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#f4ead9"), 1.5, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x, y = self.width()-15, self.height()/2
        painter.drawPolyline([QPointF(x-4,y-2), QPointF(x,y+2), QPointF(x+4,y-2)])
        painter.end()

    def showPopup(self):
        from PySide6.QtGui import QRegion
        popup = self.view().window()
        if popup is self.window():
            super().showPopup()
            return
        if not popup.property("squareDrawer"):
            popup.setWindowFlags(popup.windowFlags() | Qt.WindowType.FramelessWindowHint
                                 | Qt.WindowType.NoDropShadowWindowHint)
            popup.setObjectName("squareComboDrawer")
            popup.setStyleSheet("QFrame#squareComboDrawer { background:#1d1d1c; border:0; border-radius:0; padding:0; }")
            popup.setProperty("squareDrawer", True)
        popup.clearMask()
        super().showPopup()
        # Restrict the native popup itself, including the non-client corners.
        popup.setMask(QRegion(popup.rect()))
        import sys
        if sys.platform == "win32":
            import ctypes as C
            try:
                hwnd = C.c_void_p(int(popup.winId()))
                for attribute, value in ((33, 1), (34, 0xfffffffe)):
                    setting = C.c_uint(value)
                    C.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attribute, C.byref(setting), C.sizeof(setting))
            except (AttributeError, OSError):
                pass


class ResourcePopup(QDialog):
    def __init__(self, parent, anchor):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.NoDropShadowWindowHint)
        self.anchor = anchor

    def mousePressEvent(self, event):
        # Qt normally replays the dismissing press on the underlying combo.
        if self.anchor.rect().contains(self.anchor.mapFromGlobal(event.globalPosition().toPoint())):
            self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
            self.reject()
            return
        super().mousePressEvent(event)


class WallpaperSource(PanelCombo):
    requested = Signal()

    def showPopup(self):
        self.requested.emit()


class WallpaperMenuDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(0, 40)

    def paint(self, painter, option, index):
        rect = option.rect
        if option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(rect, QColor("#302a24"))
        painter.save()
        painter.setPen(QColor("#f4ead9"))
        arrow = self.parent().property("categories") and index.row() > 0
        area = rect.adjusted(14, 0, -28 if arrow else -10, 0)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon):
            icon.paint(painter, area.left(), rect.center().y() - 16, 22, 32)
            area.adjust(30, 0, 0, 0)
        title = option.fontMetrics.elidedText(index.data(), Qt.TextElideMode.ElideRight, area.width())
        painter.drawText(area, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)
        if arrow:
            x = rect.right() - 15
            y = rect.top() + rect.height() / 2
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(painter.pen().color())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon([QPointF(x, y - 4), QPointF(x + 6, y), QPointF(x, y + 4)])
        if index.row() == self.parent().property("activeRow"):
            painter.fillRect(rect.left(), rect.bottom()-1, rect.width(), 2, QColor("#df6931"))
        painter.restore()


class Completion(QObject):
    finished = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.finished.connect(self.deliver, Qt.ConnectionType.QueuedConnection)

    def deliver(self, callback, result, error):
        callback(result, error)


class Job(QRunnable):
    def __init__(self, operation, callback, completion):
        super().__init__()
        self.operation = operation
        self.callback = callback
        self.completion = completion

    def run(self):
        try:
            result = self.operation()
        except Exception as error:
            result, failure = None, str(error)
        else:
            failure = None
        try:
            self.completion.finished.emit(self.callback, result, failure)
        except RuntimeError:
            # Qt may have torn down the signal object while the app is closing.
            pass


completion = None


def submit(operation, callback):
    global completion
    if completion is None:
        completion = Completion()
    QThreadPool.globalInstance().start(Job(operation, callback, completion))


class PanelTitleBar(QWidget):
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window().windowHandle()
            if window and window.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)


class PanelCloseButton(QPushButton):
    def __init__(self):
        super().__init__()
        self.setObjectName("panelClose")
        self.setFixedSize(44, 42)
        self.setAccessibleName("关闭")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(self.palette().buttonText().color(), 1.5,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.translate(self.width() / 2, self.height() / 2)
            painter.drawLine(QPointF(-5, -5), QPointF(5, 5))
            painter.drawLine(QPointF(-5, 5), QPointF(5, -5))


class PanelDialog(QDialog):
    def __init__(self, desk, title, *, resizable=False):
        super().__init__(desk.menu)
        self.setObjectName("uttuPopup")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(title)
        self.setWindowIcon(desk.windowIcon())
        self.setStyleSheet(desk.panel_style)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        bar = PanelTitleBar()
        bar.setObjectName("panelTitleBar")
        bar.setFixedHeight(44)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        heading = QLabel(title)
        heading.setObjectName("panelTitle")
        heading.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bar_layout.addWidget(heading, 1)
        self.title_layout = bar_layout
        close = PanelCloseButton()
        close.clicked.connect(self.reject)
        bar_layout.addWidget(close)
        outer.addWidget(bar)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(14, 13, 14, 13)
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)
        if resizable:
            grip = QSizeGrip(self)
            grip.setFixedSize(14, 14)
            outer.addWidget(grip, 0, Qt.AlignmentFlag.AlignRight)


    def save_cancel_row(self, *, reset=None):
        row = QHBoxLayout()
        if reset is not None:
            row.addWidget(reset)
        row.addStretch()
        save = QPushButton("保存")
        cancel = QPushButton("取消")
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        row.addWidget(save)
        row.addWidget(cancel)
        return row, save


class VideoPreviews(QObject):
    """Use one muted decoder for posters and the card under the mouse."""

    def __init__(self, panel):
        super().__init__(panel)
        from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self.frame_ready)
        self.player.errorOccurred.connect(self.failed)
        self.player.durationChanged.connect(self.duration_ready)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.finish_poster)
        self.queue = []
        self.posters = {}
        self.durations = {}
        self.card = None
        self.hovered = False

    def reset(self):
        self.queue.clear()
        self.stop()

    def stop(self):
        self.card = None
        self.hovered = False
        self.timer.stop()
        self.player.stop()
        self.player.setSource(QUrl())

    def add(self, card):
        card.video_duration = self.durations.get(card.key, "")
        if card.key in self.posters:
            card.setIcon(self.posters[card.key])
        else:
            self.queue.append(card)

    def next_poster(self):
        if self.card is None and self.queue and self.parent().isVisible():
            self.play(self.queue.pop(0), False)

    def play(self, card, hovered):
        if self.card is card and self.hovered == hovered:
            return
        self.stop()
        self.card, self.hovered = card, hovered
        self.player.setLoops(-1 if hovered else 1)
        self.player.setSource(QUrl.fromLocalFile(str(card.key.resolve())))
        if not hovered:
            self.timer.start(1800)
        self.player.play()

    def leave(self, card):
        if self.card is card and self.hovered:
            if card.key in self.posters:
                card.setIcon(self.posters[card.key])
            self.stop()
            self.next_poster()

    def duration_ready(self, milliseconds):
        if self.card is None or milliseconds <= 0:
            return
        minutes, seconds = divmod(milliseconds // 1000, 60)
        label = f"{minutes}:{seconds:02d}"
        self.durations[self.card.key] = label
        self.card.video_duration = label
        self.card.update()

    def frame_ready(self, frame):
        card = self.card
        if card is None or not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        image = image.scaled(420, 240, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        icon = QIcon(QPixmap.fromImage(image))
        self.posters.setdefault(card.key, icon)
        card.setIcon(icon)
        if not self.hovered:
            self.timer.start(0)

    def failed(self, *_):
        if self.card is not None:
            self.timer.start(0)

    def finish_poster(self):
        self.stop()
        self.next_poster()


class PlacementBadge(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.checked = False
        self.setGeometry(94, 10, 18, 18)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor("#e98d59" if self.checked else "#d3b69d"))
            painter.setBrush(QColor(29, 25, 22, 224))
            painter.drawRoundedRect(QRectF(1, 1, 16, 16), 3, 3)
            if self.checked:
                mark = QPainterPath()
                mark.moveTo(5, 9)
                mark.lineTo(8, 12)
                mark.lineTo(13, 6)
                pen = painter.pen()
                pen.setWidthF(1.6)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(mark)


def paint_favorite(painter, right, top, size):
    """Dark folded corner with a diagonal metal paperclip, in logical pixels."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(right - size, top)
    painter.scale(size / 32, size / 32)
    corner = QPainterPath()
    corner.moveTo(0, 0)
    corner.lineTo(32, 0)
    corner.lineTo(32, 32)
    corner.closeSubpath()
    painter.fillPath(corner, QColor(24, 19, 13, 211))

    clip = QPainterPath()
    clip.moveTo(22, 18)
    clip.lineTo(14, 10)
    clip.cubicTo(10, 6, 16, 1, 20, 5)
    clip.lineTo(28, 13)
    clip.cubicTo(31, 16, 27, 20, 24, 17)
    clip.lineTo(17, 10)
    clip.cubicTo(15.5, 8.5, 17.5, 6.5, 19, 8)
    clip.lineTo(24, 13)
    for color, width in (("#241c14", 3.2), ("#d9cdb1", 1.55)):
        painter.strokePath(clip, QPen(QColor(color), width, Qt.PenStyle.SolidLine,
                                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.restore()


class ResourceCard(QToolButton):
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.favorite = False
        self.overlay_text = ""

    def set_overlay(self, text):
        if self.overlay_text != text:
            self.overlay_text = text
            self.setAccessibleDescription(text)
            self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        if getattr(self, "video_previews", None):
            self.video_previews.play(self, True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        if getattr(self, "video_previews", None):
            self.video_previews.leave(self)

    def paintEvent(self, event):
        if self.objectName() == "wallpaperTile":
            with QPainter(self) as painter:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
                clip = QPainterPath()
                clip.addRoundedRect(rect, 8, 8)
                painter.setClipPath(clip)
                painter.fillRect(rect, QColor("#25201c"))
                image = self.icon().pixmap(self.size(), self.devicePixelRatioF())
                if not image.isNull():
                    size = image.size()
                    size.scale(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
                    target = QRectF(0, 0, size.width(), size.height())
                    target.moveCenter(rect.center())
                    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    painter.drawPixmap(target, image, QRectF(image.rect()))
                if image.isNull() and not self.overlay_text:
                    painter.setPen(QColor("#c4b4a3"))
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                                     self.property("previewStatus") or "加载中…")
                if self.overlay_text:
                    painter.fillRect(rect, QColor(12, 10, 9, 190))
                    painter.setPen(QColor("#fff2df"))
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.overlay_text)
                elif self.underMouse() and not getattr(self, "video_previews", None):
                    metrics = self.fontMetrics()
                    caption = QRectF(rect)
                    caption.setTop(rect.bottom() - metrics.height() - 14)
                    painter.fillRect(caption, QColor(18, 15, 13, 195))
                    painter.setPen(QColor("#fff2df"))
                    title = metrics.elidedText(self.text(), Qt.TextElideMode.ElideRight,
                                               int(caption.width()) - 20)
                    painter.drawText(caption, Qt.AlignmentFlag.AlignCenter, title)
                if getattr(self, "video_previews", None) and not self.overlay_text:
                    if not self.underMouse() or image.isNull():
                        badge = QRectF(0, 0, 32, 32)
                        badge.moveCenter(rect.center())
                        painter.setPen(QColor(255, 255, 255, 225))
                        painter.setBrush(QColor(20, 16, 14, 60))
                        painter.drawEllipse(badge)
                        center = badge.center()
                        triangle = QPainterPath()
                        triangle.moveTo(center.x() - 4, center.y() - 7)
                        triangle.lineTo(center.x() + 7, center.y())
                        triangle.lineTo(center.x() - 4, center.y() + 7)
                        triangle.closeSubpath()
                        painter.fillPath(triangle, QColor("#ffffff"))
                    duration = getattr(self, "video_duration", "")
                    if duration:
                        metrics = self.fontMetrics()
                        width = metrics.horizontalAdvance(duration) + 8
                        label = QRectF(rect.right() - width - 6, rect.bottom() - metrics.height() - 7,
                                       width, metrics.height() + 2)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(QColor(20, 16, 14, 170))
                        painter.drawRoundedRect(label, 3, 3)
                        painter.setPen(QColor("#ffffff"))
                        painter.drawText(label, Qt.AlignmentFlag.AlignCenter, duration)
                if self.favorite:
                    paint_favorite(painter, rect.right(), rect.top(), 27)
                painter.setClipping(False)
                painter.setPen(QColor("#ef8850" if self.underMouse() or self.hasFocus() or self.isChecked()
                                      else "#824828"))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(clip)
            return
        if not self.overlay_text:
            super().paintEvent(event)
            if self.favorite and not hasattr(self, "placement_badge"):
                with QPainter(self) as painter:
                    paint_favorite(painter, (self.width() + self.iconSize().width()) / 2, 6, 26)
            return

        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        ratio = self.devicePixelRatioF()
        thumbnail = option.icon.pixmap(option.iconSize, ratio)
        if thumbnail.isNull():
            thumbnail = QPixmap(option.iconSize * ratio)
            thumbnail.setDevicePixelRatio(ratio)
            thumbnail.fill(Qt.GlobalColor.transparent)
        size = thumbnail.deviceIndependentSize()
        rect = QRectF(0, 0, size.width(), size.height())

        # Draw into the icon itself so Qt places the overlay exactly where
        # it normally paints the unmodified thumbnail.
        with QPainter(thumbnail) as overlay:
            overlay.fillRect(rect, QColor(12, 10, 9, 190))
            overlay.setFont(self.font())
            overlay.setPen(QColor("#fff2df"))
            overlay.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.overlay_text)

        option.icon = QIcon(thumbnail)
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        painter.end()


class RotationCharacterTabs(QTabBar):
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.currentIndex() >= 0:
            tab = self.tabRect(self.currentIndex())
            with QPainter(self) as painter:
                painter.fillRect(tab.left(), self.height() - 2, tab.width(), 2, QColor("#df6931"))

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta and self.count() > 1:
            step = -1 if delta > 0 else 1
            self.setCurrentIndex((self.currentIndex() + step) % self.count())
        event.accept()


class OutfitCheckBox(QCheckBox):
    def hitButton(self, pos):
        return self.rect().contains(pos)


class ResourceLibrary(PanelDialog):
    bundle_progress = Signal(str)

    def __init__(self, desk, people=False, *, rotation_people=None, binding_stem=None):
        self.rotation_people = list(rotation_people) if rotation_people is not None else None
        self.binding_stem = binding_stem
        self.selected_wallpaper = desk.state.get("outfit_wallpapers", {}).get(binding_stem) if binding_stem else None
        heading = "选择人物" if rotation_people is not None else "绑定壁纸" if binding_stem else (
            "人物档案" if people else "背景剪贴簿")
        super().__init__(desk, heading, resizable=True)
        self.desk = desk
        self.people = people
        self.favorite_key = "favorite_characters" if people else "favorite_wallpapers"
        self.adding_companion = False
        self.generation = 0
        self.busy = False
        self.downloading_key = None
        self.card_overlay = ""
        self.bundle_progress.connect(self.show_bundle_progress, Qt.ConnectionType.QueuedConnection)
        self.resize(828 if people else 930, 620)
        layout = self.body
        controls = QHBoxLayout()
        if people:
            self.group = PanelCombo()
            self.group.addItem("本地资源", None)
            self.group.currentIndexChanged.connect(self.change_group)
        else:
            self.group = WallpaperSource()
            self.group.addItem("本地资源")
            self.browsing = False
            self.local_category = None
            self.category = None
            self.group.requested.connect(self.choose_source)
            self.sources = None
            self.folder = None
            self.group.setFixedWidth(147)
        if people:
            self.group.setMinimumWidth(155)
        controls.addWidget(self.group)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索人物" if people else "搜索壁纸")
        self.search.textChanged.connect(self.change_group)
        controls.addWidget(self.search, 1)
        if not people:
            self.online = QPushButton("浏览 UTTU")
            self.online.clicked.connect(self.reject if binding_stem else self.toggle_wallpaper_source)
            self.video_previews = VideoPreviews(self)
            if binding_stem:
                self.online.setText("取消")
                self.clear_binding = QPushButton("取消绑定")
                self.clear_binding.clicked.connect(self.unbind_wallpaper)
                controls.addWidget(self.clear_binding)
                self.confirm_binding = QPushButton("保存")
                self.confirm_binding.clicked.connect(self.confirm_wallpaper)
                controls.addWidget(self.confirm_binding)
                controls.addWidget(self.online)
            else:
                controls.addWidget(self.online)
                from audio_settings import LayoutButton
                add = PanelCombo()
                add.setFixedWidth(98)
                add.addItem("本地导入")
                add.addItem("导入图片")
                add.addItem("导入视频")
                add.activated.connect(self.import_wallpaper_choice)
                self.import_menu = add
                controls.addWidget(add)
                adjust = LayoutButton()
                adjust.setFixedSize(34, 32)
                adjust.setAccessibleName("调整当前壁纸布局")
                adjust.clicked.connect(self.edit_layout)
                controls.addWidget(adjust)
        else:
            if rotation_people is not None:
                self.group.setEnabled(False)
                self.select_all = QPushButton()
                self.select_all.clicked.connect(self.toggle_all_people)
                controls.addWidget(self.select_all)
                self.update_select_all()
                self.online = QPushButton("取消")
                self.online.clicked.connect(self.reject)
                confirm = QPushButton("保存")
                confirm.clicked.connect(self.accept)
                controls.addWidget(confirm)
                controls.addWidget(self.online)
            else:
                self.online = QPushButton("浏览 UTTU")
                self.online.clicked.connect(self.load_catalog)
                controls.addWidget(self.online)
                self.person_filters = {}
                self.filter_row = 0
                self.filter_button = WallpaperSource()
                self.filter_button.addItem("筛选人物")
                self.filter_button.setFixedWidth(106)
                self.filter_button.requested.connect(self.choose_person_filter)
                controls.addWidget(self.filter_button)
                self.filter_button.hide()
                self.management = WallpaperSource()
                self.management.addItem("人物管理")
                self.management.setFixedWidth(106)
                self.management.requested.connect(self.toggle_management)
                controls.addWidget(self.management)
                for command in ("visibility", "pin", "companion", "rotation"):
                    self.management.addItem("", command)
                drawer = self.management_drawer = QListView(self)
                drawer.parent_combo = self.management
                drawer.setStyleSheet(self.management.styleSheet())
                drawer.setModel(self.management.model())
                drawer.setItemDelegate(ResourceGroupDelegate(drawer))
                drawer.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                drawer.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                drawer.setSelectionMode(QListView.SelectionMode.NoSelection)
                drawer.clicked.connect(self.select_management_item)
                drawer.hide()
                self.update_visibility_button()
        if people:
            controls.setSpacing(10)
            for index in range(controls.count()):
                controls.itemAt(index).widget().setFixedHeight(37)
        layout.addLayout(controls)
        self.status = QLabel()
        self.status.setObjectName("panelStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical { width: 6px; background: transparent; margin: 5px 0; }"
            "QScrollBar::handle:vertical { background: #85817d; border-radius: 3px; min-height: 36px; }"
            "QScrollBar::handle:vertical:hover { background: #ada69f; }"
        )
        panel = QWidget()
        self.grid = QGridLayout(panel)
        if people:
            self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            self.grid.setHorizontalSpacing(8)
            self.grid.setContentsMargins(4, 0, 4, 0)
        else:
            self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.grid.setContentsMargins(0, 0, 16, 0)
            self.grid.setSpacing(10)
            for column in range(3):
                self.grid.setColumnStretch(column, 1)
        scroll.setWidget(panel)
        layout.addWidget(scroll, 1)
        self.scroll = scroll
        self.pending_thumbnails = []
        scroll.verticalScrollBar().valueChanged.connect(self.schedule_thumbnails)
        scroll.verticalScrollBar().rangeChanged.connect(self.schedule_thumbnails)
        self.catalog = None
        self.render()

    def run_task(self, operation, finish, message, *, card_key=None, overlay="下载中…", finish_when_hidden=False):
        if self.busy:
            return
        self.busy = True
        self.set_downloading_card(card_key, overlay)
        self.status.setText(message)
        source = self.online if self.people else self.group
        source.setEnabled(False)
        if self.binding_stem:
            self.clear_binding.setEnabled(False)
            self.confirm_binding.setEnabled(False)
        else:
            self.online.setEnabled(False)

        task = ("人物" if self.people else "壁纸") + " · " + message.split("「")[0].rstrip("…")[:18]
        diagnostics.event("资源任务开始", task)
        def complete(result, error):
            if self.binding_stem:
                from shiboken6 import isValid
                if not isValid(self) or not self.isVisible():
                    return
                self.clear_binding.setEnabled(self.has_wallpaper_binding())
                self.confirm_binding.setEnabled(True)
            if error:
                diagnostics.failed(task + "失败", error)
            else:
                diagnostics.event("资源任务完成", task)
            self.busy = False
            self.set_downloading_card(None)
            if not self.isVisible() and not finish_when_hidden:
                return
            source.setEnabled(True)
            self.online.setEnabled(True)
            if error:
                self.status.setText("操作失败 · " + error)
            else:
                self.status.clear()
                finish(result)

        submit(operation, complete)

    def set_downloading_card(self, key, overlay="下载中…"):
        self.downloading_key = key
        self.card_overlay = overlay if key is not None else ""
        for index in range(self.grid.count()):
            card = self.grid.itemAt(index).widget()
            card.set_overlay(self.card_overlay if card.key == key else "")

    def edit_layout(self):
        from audio_settings import WallpaperEditor
        WallpaperEditor(self.desk).adjust_wallpaper()

    def load_catalog(self):
        if self.group.currentData():
            self.group.setCurrentIndex(0)
            return

        def loaded(data):
            self.catalog = data
            if self.group.count() == 1:
                self.group.addItem("UTTU 人物", "people")
            if self.group.currentIndex() == 1:
                self.render()
            else:
                self.group.setCurrentIndex(1)
        self.run_task(uttu.character_catalog, loaded, "正在读取 UTTU 目录…")

    def toggle_wallpaper_source(self):
        if self.browsing:
            self.select_wallpapers()
            return
        self.browsing = True
        self.online.setText("返回本地")
        self.group.setItemText(0, "UTTU")
        self.choose_source()

    def select_wallpapers(self, category=None, folder=None, *, local=None):
        self.browsing = bool(category)
        if not self.binding_stem:
            self.online.setText("返回本地" if self.browsing else "浏览 UTTU")
        self.local_category = local
        diagnostics.event("剪贴簿筛选", f"{category or local or '全部'} / {folder or '全部'}")
        self.folder = folder
        self.catalog = self.sources[0][category] if category else None
        label = category or local or "本地资源"
        if folder:
            label += " · " + self.sources[1].get(folder, folder)
        self.category = category
        self.group.setItemText(0, self.group.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, 105))
        self.render()

    def choose_source(self):
        popup = ResourcePopup(self, self.group)
        popup.setStyleSheet("QDialog { background:#1d1d1c; border:0; border-radius:0; }")
        layout = QHBoxLayout(popup)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.setSpacing(0)
        categories = QListWidget()
        categories.setProperty("categories", self.browsing)
        versions = QListWidget()
        for view in (categories, versions):
            view.setMouseTracking(True)
            view.setItemDelegate(WallpaperMenuDelegate(view))
            view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            view.setStyleSheet("""
                QListWidget { background: #1d1d1c; border: 0; border-radius:0; outline: 0; }
                QScrollBar:vertical { width: 6px; background: transparent; }
                QScrollBar::handle:vertical { background: #85817d; min-height: 36px; border-radius: 3px; }
                QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            """)
            layout.addWidget(view, 0, Qt.AlignmentFlag.AlignTop)
        labels = ["本地资源" if self.browsing else "全部", *uttu.Scrapbook.categories.values()]
        if not self.browsing:
            labels.append("视频")
        categories.addItems(labels)
        categories.setCurrentRow(labels.index((self.category if self.browsing else self.local_category) or labels[0]))
        categories.setProperty("activeRow", categories.currentRow())
        categories.setFixedSize(self.group.width(), 40 * len(labels))
        versions.setFixedSize(225, 320)
        versions.hide()
        layout.setSizeConstraint(QHBoxLayout.SizeConstraint.SetFixedSize)
        popup.move(self.group.mapToGlobal(self.group.rect().bottomLeft()))

        def populate():
            title = labels[categories.currentRow()]
            groups, names = self.sources
            versions.clear()
            versions.addItem("全部")
            active = list(groups[title]).index(self.folder) + 1 if self.folder in groups[title] else 0
            versions.setProperty("activeRow", active)
            for folder in groups[title]:
                versions.addItem(names.get(folder, folder))
                versions.item(versions.count()-1).setData(Qt.ItemDataRole.UserRole, folder)

            versions.setCurrentRow(active)
            versions.scrollToItem(versions.currentItem(), QListView.ScrollHint.PositionAtCenter)

        def open_category(item):
            if not self.browsing:
                self.select_wallpapers(local=item.text() if categories.row(item) else None)
                popup.accept()
                return
            if categories.row(item) == 0:
                self.select_wallpapers()
                popup.accept()
                return
            categories.setProperty("activeRow", categories.row(item))
            categories.viewport().update()
            versions.show()
            if self.sources:
                populate()
            elif versions.count() == 0 or not versions.item(0).text().startswith("正在读取"):
                versions.clear()
                versions.addItem("正在读取 UTTU…")
                def loaded(data, error):
                    if data:
                        diagnostics.event("UTTU 目录读取完成", str({k: len(v) for k, v in data[0].items()}))
                        self.sources = data
                    else:
                        diagnostics.failed("UTTU 目录失败", error)
                    if self.source_popup is not popup or not popup.isVisible():
                        return
                    if error:
                        versions.clear()
                        versions.addItem("读取失败，请重新选择分类")
                    else:
                        populate()
                submit(uttu.scrapbook, loaded)

        def select_version(item):
            if self.sources and versions.item(0).text() == "全部":
                self.select_wallpapers(labels[categories.currentRow()], item.data(Qt.ItemDataRole.UserRole))
                popup.accept()

        self.source_popup = popup
        categories.itemClicked.connect(open_category)
        versions.itemClicked.connect(select_version)
        if self.category:
            open_category(categories.currentItem())
        popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        popup.exec()
        self.source_popup = None
        popup.deleteLater()

    def choose_person_filter(self):
        popup = ResourcePopup(self, self.filter_button)
        popup.setStyleSheet("QDialog {background:transparent; border:0;}")
        popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        layout = QHBoxLayout(popup)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        choices, categories = QListWidget(), QListWidget()
        for view in (choices, categories):
            view.setMouseTracking(True)
            view.setItemDelegate(WallpaperMenuDelegate(view))
            view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            view.setStyleSheet("QListWidget { background:#1d1d1c; border:0; border-radius:0; outline:0; }")
            layout.addWidget(view, 0, Qt.AlignmentFlag.AlignTop)
        categories.setProperty("categories", True)
        categories.addItems(["全部", "稀有度", "角色灵感"])
        categories.setFixedSize(self.filter_button.width(), 120)
        choices.hide()
        layout.setSizeConstraint(QHBoxLayout.SizeConstraint.SetFixedSize)
        origin = self.filter_button.mapToGlobal(self.filter_button.rect().bottomLeft())
        popup.move(origin)
        categories.setProperty("activeRow", self.filter_row)

        def apply_filters():
            count = len(self.person_filters)
            self.filter_button.setItemText(0, "筛选人物" + (f"·{count}" if count else ""))
            self.render()

        def expand(item):
            row = categories.row(item)
            self.filter_row = row
            if not row:
                self.person_filters.clear()
                categories.setProperty("activeRow", 0)
                categories.viewport().update()
                choices.hide()
                layout.activate()
                popup.move(origin)
                apply_filters()
                return
            categories.setProperty("activeRow", row)
            categories.viewport().update()
            field = "stars" if row == 1 else "attribute"
            choices.clear()
            choices.addItem("全部")
            active = 0
            for value, label in options[field]:
                choices.addItem(label)
                option = choices.item(choices.count() - 1)
                option.setData(Qt.ItemDataRole.UserRole, value)
                if field == "attribute":
                    icon = Path(__file__).parent / "assets" / "afflatus" / (value.lower() + ".png")
                    option.setIcon(QIcon(str(icon)))
                if value == self.person_filters.get(field):
                    active = choices.count() - 1
            choices.setProperty("activeRow", active)
            choices.setFixedSize(112, choices.count() * 40)
            choices.show()
            layout.activate()
            popup.move(origin.x() - choices.width(), origin.y())

        def select(item):
            field = "stars" if self.filter_row == 1 else "attribute"
            value = item.data(Qt.ItemDataRole.UserRole)
            if value:
                self.person_filters[field] = value
            else:
                self.person_filters.pop(field, None)
            choices.setProperty("activeRow", choices.row(item))
            choices.viewport().update()
            apply_filters()

        options = {
            "stars": [(str(n), f"{n} 星") for n in range(6, 1, -1)],
            "attribute": [("Mineral", "岩"), ("Star", "星"), ("Plant", "木"),
                          ("Beast", "兽"), ("Spirit", "灵"), ("Intellect", "智")],
        }
        categories.itemClicked.connect(expand)
        choices.itemClicked.connect(select)
        if self.filter_row:
            expand(categories.item(self.filter_row))
        popup.exec()
        popup.deleteLater()

    def change_group(self, *_):
        if self.people and self.rotation_people is None:
            online = bool(self.group.currentData())
            self.online.setText("返回本地" if online else "浏览 UTTU")
            self.management_drawer.hide()
            self.management.setVisible(not online)
            self.filter_button.setVisible(online)
        self.render()

    def render(self):
        if not self.people:
            self.video_previews.reset()
        self.generation += 1
        self.pending_thumbnails.clear()
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()

        group = self.group.currentData() if self.people else (self.folder or "all" if self.catalog else None)
        if group and self.people:
            stars = self.person_filters.get("stars")
            attribute = self.person_filters.get("attribute")
            items = [card for card, rarity, attributes in self.catalog
                     if (not stars or stars == rarity) and (not attribute or attribute in attributes)]
        elif group == "all":
            items = [item for entries in self.catalog.values() for item in entries]
            versions = {id(item): version for version, entries in self.catalog.items() for item in entries}
        elif group:
            items = self.catalog[group]
        elif self.people:
            items = []
            for slug, record in self.desk.state.get("characters", {}).items():
                title = record.get("title") or slug
                if title.casefold() == slug.casefold():
                    title = {"sentinel": "玛丽安娜", "marsha": "玛尔莎"}.get(slug, title)
                items.append((title, slug, record.get("thumb") or ""))
        else:
            paths = [self.desk.default_wallpaper, *map(Path, self.desk.state.get("library", []))]
            paths += sorted((self.desk.backgrounds).rglob("*.webp"))
            if self.local_category == "视频":
                paths = [path for path in paths if is_video_wallpaper(path)]
            elif self.local_category:
                folders = dict(zip(uttu.Scrapbook.categories.values(),
                                   ("main_story", "character_story", "illustrations", "backgrounds")))
                folder = self.desk.backgrounds / folders[self.local_category]
                paths = [p for p in paths if p.is_relative_to(folder)]
            items = [("箱子内" if p == self.desk.default_wallpaper else p.stem, p, "")
                     for p in dict.fromkeys(paths) if p.is_file()]

        query = self.search.text().strip().casefold()
        items = [item for item in items if query in f"{item[0]} {item[1]}".casefold()]
        favorites = {key: rank for rank, key in enumerate(self.desk.state.get(self.favorite_key, ()))}
        rows = []
        for item in items:
            item_group = versions[id(item)] if group == "all" and not self.people else group
            # Use the same ID for a catalog entry and its downloaded copy.
            resource_id = item[1] if self.people else self.wallpaper_path(item, item_group)
            rows.append((item, item_group, resource_id))
        # Sort the view only. Unpinned entries retain their original relative order.
        rows.sort(key=lambda row: favorites.get(row[2], len(favorites)))
        for index, (item, item_group, resource_id) in enumerate(rows):
            title, key, thumb = item
            card = ResourceCard(key)
            card.resource_id = resource_id
            card.favorite = resource_id in favorites
            card.set_overlay(self.card_overlay if key == self.downloading_key else "")
            card.setObjectName("resourceCard")
            if self.people:
                card.setStyleSheet(
                    "QToolButton#resourceCard { border: 0; background: transparent; padding: 4px; }"
                    "QToolButton#resourceCard:hover, QToolButton#resourceCard:focus { color: #ef8850; }"
                )
            card.setText(title)
            if not self.binding_stem and self.rotation_people is None:
                card.setToolTip("右键管理人物" if self.people else "右键管理壁纸")
            card.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            card.setIconSize(QSize(108, 108) if self.people else QSize(208, 116))
            if self.people:
                card.setFixedSize(124, 145)
                if (self.adding_companion or self.rotation_people is not None) and not group:
                    card.placement_badge = PlacementBadge(card)
            card.clicked.connect(partial(self.activate, item, item_group))
            if not self.people:
                card.setObjectName("wallpaperTile")
                card.setAttribute(Qt.WidgetAttribute.WA_Hover)
                card.setAccessibleName(title)
                card.setMinimumSize(160, 142)
                card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                card.setCheckable(True)
                if self.binding_stem:
                    card.binding_path = resource_id
                else:
                    card.setChecked(isinstance(key, Path) and str(key) == self.desk.state.get("wallpaper"))
                    card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                    card.customContextMenuRequested.connect(partial(self.wallpaper_menu, card, item, item_group))
            if self.rotation_people is not None:
                card.placement_badge.checked = key in self.rotation_people
            elif self.people:
                card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                card.customContextMenuRequested.connect(partial(self.character_menu, card, title, key))
            cols = 6 if self.people else 3
            self.grid.addWidget(card, index // cols, index % cols)
            if isinstance(key, Path):
                if not self.people and is_video_wallpaper(key):
                    card.video_previews = self.video_previews
                    card.setProperty("previewStatus", "视频")
                    self.video_previews.add(card)
                else:
                    card.setIcon(QIcon(str(key)))
            elif self.people and not group:
                record = self.desk.state["characters"][key]
                stem = record.get("default")
                portrait = self.desk.character_assets / "l2d" / "l2d-thumbs" / f"{stem}.webp"
                if portrait.is_file():
                    card.setIcon(QIcon(str(portrait)))
                elif thumb or stem:
                    self.pending_thumbnails.append((card, thumb or f"{uttu.ART}/headicon_small/{stem}.webp"))
            elif thumb:
                local = uttu.wallpaper_folder(self.desk.backgrounds, item_group) / Path(key).with_suffix(".webp").name if not self.people else None
                if local and local.is_file():
                    card.setIcon(QIcon(str(local)))
                else:
                    self.pending_thumbnails.append((card, thumb))
        if self.people and self.adding_companion and not group:
            self.refresh_placement_checks()
        if self.binding_stem:
            self.update_binding_checks()
        self.grid.activate()
        self.scroll.verticalScrollBar().setValue(0)
        self.schedule_thumbnails()
        if not self.people:
            self.video_previews.next_poster()

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule_thumbnails()
        if not self.people:
            self.video_previews.next_poster()

    def hideEvent(self, event):
        if not self.people:
            self.video_previews.stop()
        super().hideEvent(event)

    def schedule_thumbnails(self, *_):
        QTimer.singleShot(40, self, self.load_visible_thumbnails)

    def load_visible_thumbnails(self):
        if not self.isVisible() or not self.pending_thumbnails:
            return
        viewport = self.scroll.viewport()
        visible = viewport.rect().adjusted(0, -160, 0, 160)
        pending = []
        for card, url in self.pending_thumbnails:
            position = card.mapTo(viewport, card.rect().topLeft())
            if visible.intersects(card.rect().translated(position)):
                self.thumbnail(card, url)
            else:
                pending.append((card, url))
        self.pending_thumbnails = pending

    def verify_character(self, title, slug):
        """Re-check the character against the website and fill in anything missing,
        including variants, motions, expressions and voices added upstream."""
        record = self.desk.state.get("characters", {}).get(slug) or {}
        before_stems = set(record.get("resource_stems", ())) | {
            stem for _, stem in record.get("variants", ())
        }
        before_voices = (record.get("bundle") or {}).get("voices", 0)
        thumb = record.get("thumb", "")
        current = self.desk.current_stem() if self.desk.state.get("character") == slug else None

        def verify():
            return character_assets.install_character(
                slug, self.desk.character_assets,
                self.desk.character_assets, self.bundle_progress.emit
            )

        def verified(result):
            result.setdefault("title", record.get("title") or title)
            result.setdefault("thumb", record.get("thumb") or thumb)
            result["voice_language"] = record.get("voice_language", "en")
            self.desk.state.setdefault("characters", {})[slug] = result
            self.desk.save_scene()
            self.render()
            after_stems = set(result.get("resource_stems", ())) | {
                stem for _, stem in result.get("variants", ())
            }
            new_stems = after_stems - before_stems
            pack = result.get("bundle") or {}
            new_voices = max(0, pack.get("voices", 0) - before_voices)
            notes = []
            notes.append(f"新增造型 {len(new_stems)}" if new_stems else "造型无变化")
            notes.append(f"新增语音 {new_voices}" if new_voices else "语音无变化")
            if pack.get("failed"):
                notes.append("仍需补齐：" + "、".join(pack["failed"]))
            if pack.get("unavailable") or pack.get("missing_files"):
                count = len(pack.get("unavailable", ())) + pack.get("missing_files", 0)
                notes.append(f"来源站缺少 {count} 项")
            complete = not new_stems and not new_voices and not pack.get("failed") and not (
                pack.get("unavailable") or pack.get("missing_files")
            )
            if complete:
                notes.insert(0, "已是最新")
            issues = sum(bool(items) for items in pack.get("interaction_compatibility", {}).values())
            if issues:
                notes.append(f"{issues} 套造型有口型或表情提示，详见运行报告")
            self.status.setText(f"「{title}」" + " · ".join(notes))

        self.run_task(verify, verified, f"正在对照网页检查「{title}」…", card_key=slug)

    def favorite_action(self, menu, card):
        label = "收藏人物" if self.people else "收藏壁纸"
        action = menu.addAction("取消收藏" if card.favorite else label)
        action.setEnabled(not self.busy)
        return action

    def toggle_favorite(self, card):
        state = self.desk.state
        previous = state.get(self.favorite_key, [])
        if card.favorite:
            state[self.favorite_key] = [key for key in previous if key != card.resource_id]
        else:
            state[self.favorite_key] = [card.resource_id, *previous]
        try:
            self.desk.write_scene()
        except OSError:
            state[self.favorite_key] = previous
            self.status.setText("收藏保存失败，请检查配置目录的写入权限。")
            return
        self.render()

    def character_menu(self, card, title, slug, position):
        menu = QMenu(self)
        favorite = self.favorite_action(menu, card)
        if self.group.currentData():
            chosen = menu.exec(card.mapToGlobal(position))
            menu.deleteLater()
            if chosen == favorite:
                self.toggle_favorite(card)
            return
        menu.setStyleSheet("""
            QMenu::item { padding: 4px 32px 4px 20px; }
            QMenu::right-arrow { right: 9px; }
        """)
        verify = menu.addAction("检查完整性")
        verify.setEnabled(not self.busy)
        languages = menu.addMenu("切换语音语言")
        languages.setEnabled(not self.busy)
        binding = menu.addAction("绑定壁纸")
        binding.setEnabled(not self.busy)
        selected = self.desk.state.get("characters", {}).get(slug, {}).get("voice_language", "en")
        actions = {}
        for code, label in voice.VOICE_LANGUAGES.items():
            action = languages.addAction(label)
            action.setCheckable(True)
            action.setChecked(code == selected)
            actions[action] = code
        # Hide the delete item when this is the last remaining character in the list.
        characters = self.desk.state.get("characters", {})
        count = len(characters)
        remove = None
        if count > 1 and slug != "marsha":
            menu.addSeparator()
            remove = menu.addAction("删除角色")
            remove.setEnabled(not self.busy)
        chosen = menu.exec(card.mapToGlobal(position))
        menu.deleteLater()
        if chosen == favorite:
            self.toggle_favorite(card)
            return
        if chosen == binding:
            self.binding_target = (title, slug)
            self.accept()
            return
        if chosen in actions:
            self.select_voice_language(slug, actions[chosen])
            return
        if chosen == verify:
            self.verify_character(title, slug)
            return
        if not remove or chosen != remove:
            return
        if QMessageBox.question(
            self, "删除角色", f"删除「{title}」及其已下载的语音、模型和动作？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        if QThreadPool.globalInstance().activeThreadCount():
            self.status.setText("资源正在处理，请稍后再试。")
            return
        desk = self.desk
        records = desk.state["characters"]
        record = records[slug]

        def owned_stems(entry):
            return set(entry.get("resource_stems", ())) | {stem for _, stem in entry["variants"]}

        stems = owned_stems(record)
        shared = {model[1] for model in desk.builtin_models.values()}
        for other, entry in records.items():
            if other != slug:
                shared.update(owned_stems(entry))

        def remove_files():
            character_assets.remove_character_assets(slug, stems - shared, desk.character_assets)
            if record.get("thumb"):
                thumbnail = desk.store / "previews" / f'{sha256(record["thumb"].encode()).hexdigest()}.webp'
                try:
                    thumbnail.unlink(missing_ok=True)
                except OSError:
                    pass

        def removed(_result):
            diagnostics.event("删除人物", slug)
            del records[slug]
            if slug in desk.state.get(self.favorite_key, ()):
                desk.state[self.favorite_key].remove(slug)
            desk.warmed_stems.difference_update(stems - shared)
            desk.remove_placed_person(slug)
            if desk.state.get("character") == slug:
                desk.use_character(next(iter(records), None), show=not desk.state.get("character_hidden"))
            else:
                desk.save_scene()
            self.update_visibility_button()
            self.render()
            self.status.setText(f"已删除「{title}」")

        self.run_task(remove_files, removed, "正在删除角色…", card_key=slug,
                      overlay="删除中…", finish_when_hidden=True)

    def select_voice_language(self, slug, language):
        assets = self.desk.character_assets
        label = voice.VOICE_LANGUAGES[language]

        def download():
            clips = voice.voice_pack(slug, assets, assets, language=language)
            if not clips:
                raise ValueError(f"未能取得{label}语音，已保留当前语言")
            return len(clips)

        def applied(count):
            diagnostics.event("切换语音", f"{slug} {language} {count} 条")
            self.desk.state["characters"][slug]["voice_language"] = language
            self.desk.save_scene()
            self.status.setText(f"已切换为{label}语音 · {count} 条")

        self.run_task(download, applied, f"正在准备{label}语音…", card_key=slug)

    def thumbnail(self, card, url):
        generation = self.generation
        key = sha256(url.encode()).hexdigest()
        path = self.desk.store / "previews" / f"{key}.webp"
        def display_image(file):
            image = QPixmap()
            try:
                if not image.loadFromData(file.read_bytes()):
                    return False
            except OSError:
                return False
            card.setIcon(QIcon(image))
            card.update()
            return True

        invalid_cache = path.is_file()
        if invalid_cache and display_image(path):
            return

        def fetch():
            if invalid_cache:
                path.unlink(missing_ok=True)
            return uttu.download(url, path)

        def show(target, error):
            if generation != self.generation or not self.isVisible():
                return
            if error or not target or not display_image(target):
                diagnostics.failed("缩略图失败", error or "无法读取")
                card.setProperty("previewStatus", "预览加载失败")
                card.update()

        submit(fetch, show)

    def wallpaper_menu(self, card, item, group, point):
        if self.busy:
            return
        menu = QMenu(self)
        dual = len(QApplication.screens()) > 1
        menu.addAction("设为主屏壁纸" if dual else "设为壁纸")
        second = menu.addAction("设为副屏壁纸") if dual else None
        favorite = self.favorite_action(menu, card)
        path = Path(card.resource_id)
        volume = menu.addAction("音量设置") if not group and is_video_wallpaper(path) else None
        menu.addSeparator()
        remove = menu.addAction("删除壁纸")
        remove.setEnabled(path.is_file() and path.resolve() != self.desk.default_wallpaper.resolve())
        chosen = menu.exec(card.mapToGlobal(point))
        menu.deleteLater()
        if not chosen:
            return
        if chosen == favorite:
            self.toggle_favorite(card)
            return
        if chosen == volume:
            self.edit_video_volume(path)
            return
        if chosen == remove:
            self.delete_wallpaper(path)
            return
        apply = partial(self.desk.apply_wallpaper, secondary=chosen == second)
        if group:
            self.run_task(partial(uttu.wallpaper, item, group, self.desk.backgrounds),
                          apply, "正在下载原图…", card_key=item[1])
        else:
            apply(item[1])

    def edit_video_volume(self, path):
        dialog = PanelDialog(self.desk, "视频音量")
        row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setAccessibleName("视频音量")
        palette = slider.palette()
        palette.setColor(QPalette.ColorRole.Highlight, QColor("#df6931"))
        palette.setColor(QPalette.ColorRole.Accent, QColor("#df6931"))
        slider.setPalette(palette)
        original = self.desk.wallpaper_video_volume(path)
        slider.setValue(original)
        label = QLabel(f"{slider.value()}%")
        def preview(value):
            label.setText(f"{value}%")
            self.desk.preview_video_wallpaper_volume(path, value)

        slider.valueChanged.connect(preview)
        row.addWidget(slider, 1)
        row.addWidget(label)
        dialog.body.addLayout(row)
        actions, save = dialog.save_cancel_row()
        save.setAutoDefault(False)
        dialog.body.addLayout(actions)
        dialog.resize(320, dialog.sizeHint().height())
        if dialog.exec():
            self.desk.state.setdefault("wallpaper_video_volumes", {})[str(path.resolve())] = slider.value()
            self.desk.save_scene()
        else:
            self.desk.preview_video_wallpaper_volume(path, original)
        dialog.deleteLater()

    def delete_wallpaper(self, path):
        from PySide6.QtCore import QFile
        state = self.desk.state
        target = path.resolve()
        if target == self.desk.default_wallpaper.resolve():
            return
        entries = state.get("library", [])
        managed = target.is_relative_to(self.desk.backgrounds.resolve()) and path.suffix.lower()==".webp"
        message = "将下载的壁纸移到回收站" if managed else "从剪贴簿移除，保留原图"
        if QMessageBox.question(self, "删除壁纸", f"{message}？\n{path.name}\n使用它的屏幕将显示系统壁纸。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        moved = QFile.moveToTrash(str(path)) if managed else True
        if not (moved[0] if isinstance(moved, tuple) else moved):
            diagnostics.event("壁纸删除失败")
            self.status.setText("无法移到回收站，图片已保留")
            return
        diagnostics.event("移到回收站" if managed else "移除导入记录")
        state["library"] = [x for x in entries if Path(x).resolve() != target]
        if str(path) in state.get(self.favorite_key, ()):
            state[self.favorite_key].remove(str(path))
        for prefix in ("", "second_"):
            key = prefix + "wallpaper"
            if state.get(key) and Path(state[key]).resolve() == target:
                state.pop(key, None)
                state[prefix + "show_wallpaper"] = False
        self.desk.save_scene()
        self.render()

    def browse_people(self):
        # Reopen the same library so the search, filters and scroll position survive.
        while True:
            self.binding_target = None
            self.exec()
            if not self.binding_target:
                break
            self.management_drawer.hide()
            self.bind_outfits(*self.binding_target)
            self.update_visibility_button()

    def bind_outfits(self, title, slug):
        from audio_settings import LayoutButton
        dialog = PanelDialog(self.desk, "绑定壁纸 · " + title)
        dialog.setMinimumWidth(410)
        outfits = self.desk.character_outfits(slug)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFixedHeight(min(6, max(1, len(outfits))) * 46)
        panel = QWidget()
        panel.setObjectName("l2dDrawer")
        panel.setStyleSheet(self.desk.drawer.styleSheet() + """
            QWidget#l2dDrawer QPushButton#variantRow { border:0; min-height:45px; }
            QWidget#l2dDrawer QPushButton#bindingPreview {
                background:transparent; border:0; padding:0; color:#eadfcd;
            }
            QWidget#l2dDrawer QPushButton#bindingPreview:disabled { color:#baaa95; }
            QWidget#l2dDrawer QPushButton#bindingPreview:hover:enabled { color:#ef8850; }
        """)
        rows = QGridLayout(panel)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        rows.setColumnStretch(0, 1)
        rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        area.setWidget(panel)
        dialog.body.addWidget(area)
        message = QLabel()
        message.setObjectName("panelStatus")
        message.setVisible(False)
        dialog.body.addWidget(message)
        bindings = self.desk.state.setdefault("outfit_wallpapers", {})

        def show_outfit(ident, stem, edit):
            if not character_assets.variant_present(stem, self.desk.character_assets):
                from shiboken6 import isValid
                message.setText("正在准备造型…")
                message.show()
                panel.setEnabled(False)

                def ready(_path, error):
                    if not isValid(dialog) or not dialog.isVisible():
                        return
                    panel.setEnabled(True)
                    if error or not character_assets.variant_present(stem, self.desk.character_assets):
                        message.setText("造型加载失败，请重试或检查人物完整性。")
                        return
                    show_outfit(ident, stem, edit)

                submit(lambda: uttu.variant_resource(stem, self.desk.character_assets), ready)
                return
            message.hide()
            path = bindings.get(stem)
            if path and not Path(path).is_file():
                message.setText("绑定的壁纸文件已失效，请重新选择。")
                message.show()
                path = None
                if not edit:
                    return
            previous = self.desk.outfit_preview, self.desk.binding_preview
            self.desk.outfit_preview = (slug, ident)
            self.desk.binding_preview = Path(path) if path else None
            self.desk.update_stage()
            if not edit:
                return
            picker = ResourceLibrary(self.desk, binding_stem=stem)
            try:
                accepted = picker.exec()
                selected = picker.selected_wallpaper
            finally:
                self.desk.outfit_preview, self.desk.binding_preview = previous
                picker.deleteLater()
                self.desk.update_stage()
            if accepted:
                if selected:
                    bindings[stem] = selected
                else:
                    bindings.pop(stem, None)
                self.desk.save_scene()
                refresh(stem)

        def refresh(stem):
            control = previews[stem]
            path = bindings.get(stem)
            control.setText("预览" if path else "未绑定")
            control.setEnabled(bool(path))

        previews = {}
        for row, (name, ident, stem) in enumerate(outfits):
            outfit = self.desk.outfit_button(name, stem)
            outfit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            preview = previews[stem] = QPushButton()
            preview.setObjectName("bindingPreview")
            preview.setFixedSize(66, 36)
            preview.setAccessibleName("预览 · " + name)
            refresh(stem)
            adjust = LayoutButton()
            adjust.setFixedSize(32, 32)
            adjust.setAccessibleName("绑定壁纸 · " + name)
            adjust.clicked.connect(lambda _=False, i=ident, s=stem: show_outfit(i, s, True))
            preview.clicked.connect(lambda _=False, i=ident, s=stem: show_outfit(i, s, False))
            outfit.clicked.connect(preview.click)
            line = row * 2
            rows.addWidget(outfit, line, 0)
            rows.addWidget(preview, line, 1)
            rows.addWidget(adjust, line, 2)
            rows.setColumnMinimumWidth(2, 44)
            if row + 1 < len(outfits):
                divider = QWidget()
                divider.setFixedHeight(1)
                divider.setStyleSheet("background:#443d35; border:none;")
                rows.addWidget(divider, line + 1, 0, 1, 3)
        try:
            dialog.exec()
        finally:
            if self.desk.outfit_preview:
                self.desk.outfit_preview = None
                self.desk.binding_preview = None
                self.desk.update_stage()
            dialog.deleteLater()

    def edit_rotation_outfits(self, panel, selected, excluded):
        desk = self.desk
        dialog = PanelDialog(desk, "剔除造型")
        dialog.setFixedWidth(panel.width())
        draft = {slug: set(excluded.get(slug, ())) for slug in selected}
        outfits = {slug: desk.character_outfits(slug) for slug in selected}
        tabs = RotationCharacterTabs()
        tabs.setExpanding(False)
        tabs.setDrawBase(False)
        tabs.setUsesScrollButtons(False)
        tabs.setElideMode(Qt.TextElideMode.ElideNone)
        tabs.setStyleSheet("""
            QTabBar::tab { color:#f4ead9; background:transparent; font-size:15px;
                padding:7px 16px 9px; border:0; }
            QTabBar::tab:hover { background:#302a24; }
        """)
        for slug in selected:
            record = desk.state["characters"][slug]
            label = record.get("title") or slug
            if label.casefold() == slug.casefold():
                label = {"sentinel": "玛丽安娜", "marsha": "玛尔莎"}.get(slug, label)
            tabs.addTab(label)
        # Keep full names at their natural widths. The viewport follows the active tab.
        strip = QScrollArea()
        strip.setFrameShape(QScrollArea.Shape.NoFrame)
        strip.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        strip.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tabs.setFixedSize(tabs.sizeHint())
        strip.setWidget(tabs)
        strip.setFixedHeight(tabs.height())
        dialog.body.addWidget(strip)
        area = QScrollArea()
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        dialog.body.addWidget(area)
        actions, _ = dialog.save_cancel_row()
        actions.insertWidget(0, QLabel("勾选的造型参与轮换"))
        dialog.body.addLayout(actions)

        original_preview = desk.outfit_preview

        def preview(slug, ident):
            desk.outfit_preview = (slug, ident)
            desk.update_stage()

        def toggle(checked, slug, stem):
            if checked:
                draft[slug].discard(stem)
            else:
                draft[slug].add(stem)

        def show_person(index):
            rect = tabs.tabRect(index)
            scroll = strip.horizontalScrollBar()
            if rect.left() < scroll.value():
                scroll.setValue(rect.left())
            elif rect.right() >= scroll.value() + strip.viewport().width():
                scroll.setValue(rect.right() + 1 - strip.viewport().width())
            slug = selected[index]
            page = QWidget()
            page.setObjectName("l2dDrawer")
            page.setStyleSheet(desk.drawer.styleSheet() + """
                QWidget#l2dDrawer QPushButton#variantRow { border:0; min-height:45px; }
                QCheckBox { background:transparent; spacing:0; padding-left:14px; }
                QCheckBox::indicator { width:17px; height:17px; }
            """)
            rows = QGridLayout(page)
            rows.setContentsMargins(0, 0, 0, 0)
            rows.setSpacing(0)
            rows.setAlignment(Qt.AlignmentFlag.AlignTop)
            rows.setColumnStretch(0, 1)
            for i, (name, ident, stem) in enumerate(outfits[slug]):
                button = desk.outfit_button(name, stem)
                button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                check = OutfitCheckBox()
                check.setFixedSize(button.height(), button.height())
                check.setAccessibleName(tabs.tabText(index) + " · " + name)
                check.setCursor(Qt.CursorShape.PointingHandCursor)
                check.setChecked(stem not in draft[slug])
                check.toggled.connect(partial(toggle, slug=slug, stem=stem))
                button.setAutoDefault(False)
                button.setAccessibleName("预览 · " + name)
                button.clicked.connect(partial(preview, slug, ident))
                rows.addWidget(button, 2 * i, 0)
                rows.addWidget(check, 2 * i, 1, Qt.AlignmentFlag.AlignCenter)
                if i:
                    line = QWidget()
                    line.setFixedHeight(1)
                    line.setStyleSheet("background:#443d35; border:none;")
                    rows.addWidget(line, 2 * i - 1, 0, 1, 2)
            area.setWidget(page)
            area.setFixedHeight(page.sizeHint().height())
            dialog.layout().activate()
            screen = dialog.screen().availableGeometry()
            overflow = dialog.sizeHint().height() - screen.height()
            if overflow > 0:
                area.setFixedHeight(max(0, area.height() - overflow))
            dialog.setFixedHeight(min(dialog.sizeHint().height(), screen.height()))
            anchor = dialog.geometry() if dialog.isVisible() else panel.geometry()
            y = anchor.top() if dialog.isVisible() else anchor.center().y() - dialog.height() // 2
            dialog.move(anchor.left(), max(screen.top(), min(y, screen.bottom() - dialog.height() + 1)))
            area.verticalScrollBar().setValue(0)

        tabs.currentChanged.connect(show_person)
        show_person(0)
        try:
            if dialog.exec():
                excluded.update(draft)
        finally:
            dialog.deleteLater()
            if desk.outfit_preview != original_preview:
                desk.outfit_preview = original_preview
                desk.update_stage()

    def rotation_settings(self):
        desk = self.desk
        config = desk.state.get("character_rotation", {})
        installed = desk.state.get("characters", {})
        selected = [slug for slug in config.get("people", []) if slug in installed]
        excluded = {slug: set(stems) for slug, stems in config.get("excluded_outfits", {}).items()
                    if slug in installed}
        from audio_settings import SettingSwitch
        panel = PanelDialog(desk, "自动轮换")
        panel.setMinimumWidth(448)
        enabled = SettingSwitch("", panel, "开启轮换")
        enabled.setChecked(config.get("enabled", False))
        grid = QGridLayout()
        grid.setHorizontalSpacing(30)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        panel.body.addLayout(grid)
        choose = QPushButton()
        exclude = QPushButton()
        for button in (choose, exclude):
            button.setStyleSheet("QPushButton { text-align:left; }")
        mode = PanelCombo()
        interval = PanelCombo()
        minutes_input = RotationMinutesEdit()
        minutes_input.setAccessibleName("自定义轮换间隔（分钟）")
        minutes_input.setPlaceholderText("输入整数")
        minutes_input.setValidator(RotationMinutesValidator(1, MAX_ROTATION_MINUTES, minutes_input))
        minutes_input.setMaximumWidth(110)
        minutes_input.setStyleSheet(
            "QLineEdit:disabled { color:#817b75; background:#242321; border-color:#443f39; }"
        )
        unit = QLabel("分钟")
        unit.setStyleSheet("QLabel:disabled { color:#817b75; }")
        timing = QHBoxLayout()
        timing.setSpacing(8)
        timing.addWidget(interval, 1)
        timing.addWidget(minutes_input)
        timing.addWidget(unit)
        for label, key in (("每次开机", "boot"),
                           ("每次开启显示器", "resume"),
                           ("每次从全屏切回桌面", "fullscreen"), ("按时间轮换", "timer")):
            mode.addItem(label, key)
        for minutes, title in ((1, "1 分钟"), (10, "10 分钟"), (30, "30 分钟"),
                               (60, "1 小时"), (360, "6 小时"), (1440, "1 天")):
            interval.addItem(title, minutes)
        mode.setCurrentIndex(max(0, mode.findData(config.get("mode", "boot"))))
        interval.addItem("自定义", "custom")
        minutes = config.get("minutes", 10)
        if type(minutes) is not int or not 1 <= minutes <= MAX_ROTATION_MINUTES:
            minutes = 10
        index = interval.findData(minutes)
        if index < 0 or config.get("custom_interval"):
            minutes_input.setText(str(minutes))
            index = interval.findData("custom")
        interval.setCurrentIndex(index)
        for row, (title, control) in enumerate((("选择人物", choose), ("剔除造型", exclude),
                                              ("自动轮换方式", mode),
                                              ("自动轮换间隔", interval))):
            control.setAccessibleName(title)
            grid.addWidget(QLabel(title), row, 0)
            if control is interval:
                grid.addLayout(timing, row, 1)
            else:
                grid.addWidget(control, row, 1)
        interval.setStyleSheet(interval.styleSheet() + "QComboBox:disabled { color:#817b75; border-color:#443f39; }")

        def update_controls():
            choose.setText(f"已选择 {len(selected)} 名人物" if selected else "选择人物")
            removed = sum(len(excluded.get(slug, ())) for slug in selected)
            exclude.setText(f"已剔除 {removed} 套造型" if removed else "剔除造型")
            exclude.setEnabled(bool(selected))
            timed = mode.currentData() == "timer"
            custom = interval.currentData() == "custom"
            interval.setEnabled(timed)
            minutes_input.setVisible(custom)
            unit.setVisible(custom)
            minutes_input.setEnabled(timed)
            unit.setEnabled(timed)
            valid = not (timed and custom) or minutes_input.hasAcceptableInput()
            has_outfit = any(stem not in excluded.get(slug, ())
                             for slug in selected for _, _, stem in desk.character_outfits(slug))
            if selected and not has_outfit:
                exclude.setText("已全部剔除，请勾选造型")
            accept.setEnabled(not enabled.isChecked() or (has_outfit and valid))

        def edit_interval():
            update_controls()
            if interval.currentData() == "custom":
                minutes_input.setFocus()
                minutes_input.selectAll()

        def pick():
            picker = ResourceLibrary(desk, people=True, rotation_people=selected)
            if picker.exec():
                selected[:] = picker.rotation_people
                update_controls()
            picker.deleteLater()

        actions, accept = panel.save_cancel_row()
        actions.insertWidget(0, enabled)
        panel.body.addLayout(actions)

        def filter_outfits():
            self.edit_rotation_outfits(panel, selected, excluded)
            update_controls()

        choose.clicked.connect(pick)
        exclude.clicked.connect(filter_outfits)
        enabled.toggled.connect(update_controls)
        mode.currentIndexChanged.connect(update_controls)
        interval.currentIndexChanged.connect(edit_interval)
        minutes_input.textChanged.connect(update_controls)
        update_controls()
        if panel.exec():
            custom = interval.currentData() == "custom"
            if custom:
                minutes = int(minutes_input.text()) if minutes_input.hasAcceptableInput() else minutes
            else:
                minutes = interval.currentData()
            desk.state["character_rotation"] = {
                "enabled": enabled.isChecked(), "people": selected,
                "excluded_outfits": {slug: sorted(stems) for slug, stems in excluded.items() if stems},
                "mode": mode.currentData(), "minutes": minutes, "custom_interval": custom,
                "last_boot": time.time() - time.monotonic(),
            }
            desk.save_scene()
            desk.configure_rotation()
        panel.deleteLater()

    def wallpaper_path(self, item, group):
        if group:
            folder = uttu.wallpaper_folder(self.desk.backgrounds, group)
            return str(folder / Path(item[1]).with_suffix(".webp").name)
        return str(item[1])

    def update_binding_checks(self):
        self.clear_binding.setEnabled(self.has_wallpaper_binding() and not self.busy)
        for i in range(self.grid.count()):
            card = self.grid.itemAt(i).widget()
            path = card.binding_path
            card.setChecked(path == self.selected_wallpaper)
        self.status.setText(("已选 · " + Path(self.selected_wallpaper).stem + "，点击保存后生效")
                            if self.selected_wallpaper else "未绑定壁纸")

    def has_wallpaper_binding(self):
        return bool(self.desk.state.get("outfit_wallpapers", {}).get(self.binding_stem))

    def unbind_wallpaper(self):
        if not self.busy and self.has_wallpaper_binding():
            self.selected_wallpaper = None
            self.accept()

    def confirm_wallpaper(self):
        if self.busy:
            return
        if not self.selected_wallpaper or Path(self.selected_wallpaper).is_file():
            self.accept()
            return
        self.status.setText("壁纸文件已失效，请重新选择。")

    def preview_binding(self, path):
        if path and not Path(path).is_file():
            self.update_binding_checks()
            self.status.setText("壁纸文件已失效，请重新选择。")
            return
        self.selected_wallpaper = str(path) if path else None
        self.desk.binding_preview = Path(path) if path else None
        self.desk.update_stage()
        self.update_binding_checks()

    def placement_characters(self):
        people = self.desk.placed_people()
        original = next(iter(people), None)
        return original, set(people) - {original}

    def update_select_all(self):
        installed = self.desk.state.get("characters", {})
        self.select_all.setEnabled(bool(installed))
        complete = installed and set(self.rotation_people).issuperset(installed)
        self.select_all.setText("取消全选" if complete else "全部选择")

    def toggle_all_people(self):
        # Include people hidden by the search and preserve the selection order.
        installed = self.desk.state.get("characters", {})
        selected = set(self.rotation_people)
        if selected.issuperset(installed):
            self.rotation_people.clear()
        else:
            self.rotation_people.extend(key for key in installed if key not in selected)
        for index in range(self.grid.count()):
            badge = self.grid.itemAt(index).widget().placement_badge
            badge.checked = bool(self.rotation_people)
            badge.update()
        self.update_select_all()

    def refresh_placement_checks(self):
        original, placed = self.placement_characters()
        for index in range(self.grid.count()):
            card = self.grid.itemAt(index).widget()
            card.placement_badge.setVisible(card.key != original)
            card.placement_badge.checked = card.key in placed
            card.placement_badge.update()

    def apply_placement(self, slug):
        original, placed = self.placement_characters()
        if slug in placed:
            self.desk.remove_placed_person(slug)
        elif slug != original and len(placed) + 1 < self.desk.max_placed_people:
            self.desk.use_companion(slug)
        self.refresh_placement_checks()

    def activate(self, item, group, _checked=False):
        title, key, thumb = item
        if self.people:
            if self.busy:
                return
            if self.rotation_people is not None:
                if key in self.rotation_people:
                    self.rotation_people.remove(key)
                else:
                    self.rotation_people.append(key)
                for i in range(self.grid.count()):
                    card = self.grid.itemAt(i).widget()
                    if card.key == key:
                        card.placement_badge.checked = key in self.rotation_people
                        card.placement_badge.update()
                        break
                self.update_select_all()
                return
            placing = self.adding_companion and not group
            if placing:
                original, placed = self.placement_characters()
                if key == original:
                    return
                if key in placed:
                    self.apply_placement(key)
                    return
                if len(placed) + 1 >= self.desk.max_placed_people:
                    self.status.setText(f"桌面最多可放置 {self.desk.max_placed_people} 名人物。")
                    return
            record = self.desk.state.get("characters", {}).get(key)
            if record and character_assets.variant_present(
                record.get("default"), self.desk.character_assets
            ):
                if placing:
                    self.apply_placement(key)
                    return
                if self.adding_companion:
                    self.status.setText("已下载。请在本地资源中勾选放置。")
                    return
                self.desk.use_character(key)
                self.update_visibility_button()
                return

            self.install_person(title, key, thumb, catalog=bool(group))
        elif self.binding_stem:
            if self.busy:
                self.update_binding_checks()
                return
            path = self.wallpaper_path(item, group)
            if path == self.selected_wallpaper:
                self.preview_binding(None)
            elif group and not Path(path).is_file():
                self.run_task(partial(uttu.wallpaper, item, group, self.desk.backgrounds),
                              self.preview_binding, "正在下载原图…", card_key=key)
            else:
                self.preview_binding(path)
        elif group:
            self.run_task(partial(uttu.wallpaper, item, group, self.desk.backgrounds),
                          self.desk.apply_wallpaper, "正在下载原图…", card_key=key)
        else:
            self.desk.apply_wallpaper(key)
            self.render()

    def show_bundle_progress(self, message):
        if self.busy and self.isVisible():
            self.status.setText(message)

    def install_person(self, title, slug, thumb, *, catalog=False):
        selected = self.desk.current_stem() if self.desk.state.get("character", "marsha") == slug else None

        def install():
            return character_assets.install_character(
                slug, self.desk.character_assets,
                self.desk.character_assets, self.bundle_progress.emit
            )

        def installed(record):
            diagnostics.event("人物登记", f"{slug} | 后台 {not self.isVisible()}")
            previous = self.desk.state.get("characters", {}).get(slug, {})
            record.update(title=title, thumb=thumb, voice_language=previous.get("voice_language", "en"))
            self.desk.state.setdefault("characters", {})[slug] = record
            if not self.isVisible():
                self.desk.save_scene()
                return
            if self.adding_companion and (catalog or self.group.currentData()):
                self.desk.save_scene()
                self.status.setText("已下载。请在本地资源中勾选放置。")
                return
            if self.adding_companion:
                if slug not in self.placement_characters()[1]:
                    self.apply_placement(slug)
                self.status.setText("点击人物头像勾选放置或取消放置。")
                return
            if selected and slug != "marsha":
                self.desk.save_scene()
            else:
                self.desk.use_character(slug)
            self.update_visibility_button()
            # The online catalog already contains this card. Keep the live scroll position.
            if not self.group.currentData():
                self.render()
            pack = record["bundle"]
            notes = [f"已保存 {len(record['variants'])} 套造型及 {pack['voices']} 条英文语音"]
            if pack["failed"]:
                notes.append("需补齐：" + "、".join(pack["failed"]))
            if not pack["voice_complete"]:
                notes.append("英文语音未下完")
            if pack["unavailable"] or pack["missing_files"]:
                count = len(pack["unavailable"]) + pack["missing_files"]
                notes.append(f"来源站缺少 {count} 项")
            issues = sum(bool(items) for items in pack.get("interaction_compatibility", {}).values())
            if issues:
                notes.append(f"{issues} 套造型有口型或表情提示，详见运行报告")
            if not pack["complete"]:
                notes.append("可在本地资源中右键「检查完整性」补齐")
            self.status.setText(" · ".join(notes))

        self.run_task(install, installed, "正在下载造型、动作、表情和英文语音…",
                      card_key=slug, finish_when_hidden=True)

    def import_wallpaper_choice(self, index):
        self.import_menu.setCurrentIndex(0)
        if index:
            self.import_local(video=index == 2)

    def import_local(self, *, video=False):
        filters = "视频 (*.mp4 *.webm *.m4v *.ogv)" if video else "图片 (*.png *.jpg *.jpeg *.webp)"
        selected, _ = QFileDialog.getOpenFileName(self, "导入视频" if video else "导入图片", "", filters)
        if selected:
            if video != is_video_wallpaper(selected):
                self.status.setText("请选择对应类型的文件。")
                return
            entries = self.desk.state.setdefault("library", [])
            if selected not in entries:
                entries.append(selected)
            self.desk.apply_wallpaper(Path(selected))
            self.select_wallpapers(local="视频" if video else None)

    def update_visibility_button(self):
        state = self.desk.state
        shown = bool(self.desk.current_stem()) and not state.get("character_hidden")
        menu = self.management
        menu.setItemText(1, "隐藏人物" if shown else "显示人物")
        menu.model().item(1).setEnabled(shown or bool(state.get("characters")))
        menu.setItemText(2, "取消置顶" if state.get("character_topmost") else "置顶人物")
        menu.setItemText(3, "完成放置" if self.adding_companion else "放置人物")
        menu.model().item(3).setEnabled(bool(self.desk.current_stem()))
        menu.setItemText(4, "自动轮换")

    def select_management_item(self, index):
        command = self.management.itemData(index.row())
        if command:
            self.manage_character(command)

    def position_management(self):
        drawer = self.management_drawer
        height = sum(drawer.sizeHintForRow(row) for row in range(self.management.count()))
        drawer.setFixedSize(self.management.width(), height)
        position = self.management.mapTo(self, self.management.rect().bottomLeft())
        drawer.move(position)
        drawer.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "management_drawer") and self.management_drawer.isVisible():
            QTimer.singleShot(0, self, self.position_management)

    def toggle_management(self):
        if self.management_drawer.isVisible():
            self.management_drawer.hide()
        else:
            self.management_drawer.show()
            self.position_management()

    def manage_character(self, command, _checked=False):
        if command == "rotation":
            self.management_drawer.hide()
            if not self.busy:
                self.rotation_settings()
                self.update_visibility_button()
            return
        if command == "visibility":
            self.toggle_character_visibility()
        elif command == "pin":
            self.toggle_topmost(not bool(self.desk.state.get("character_topmost")))
        elif command == "companion":
            self.choose_companion()
        self.update_visibility_button()
        if command == "companion" and not self.adding_companion:
            self.management_drawer.hide()
        else:
            self.position_management()

    def choose_companion(self):
        if self.busy:
            return
        self.adding_companion = not self.adding_companion
        self.status.setText("点击人物头像勾选放置或取消放置。" if self.adding_companion else "")
        self.render()

    def toggle_topmost(self, checked):
        self.desk.display_option("character_topmost", checked)

    def toggle_character_visibility(self):
        if self.busy:
            return
        state = self.desk.state
        if self.desk.current_stem():
            state["character_hidden"] = not state.get("character_hidden", False)
            diagnostics.event("人物隐藏状态", str(state["character_hidden"]))
            self.desk.save_scene()
        else:
            self.desk.use_character(next(iter(state.get("characters", {})), None))
        self.update_visibility_button()
