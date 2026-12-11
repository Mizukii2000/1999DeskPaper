"""First-run flow: pick a character and download it before the desk appears.

Kept separate from the in-app library so it can run before the main window
exists. Uses the same UTTU catalog and the same installer as the library.
"""
from PySide6.QtCore import Qt, QThread, Signal, QSize, QUrl, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QLabel, QLineEdit, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QHBoxLayout, QWidget, QFrame, QGridLayout,
    QToolButton,
)

import uttu
import character_assets

STYLE = """
QDialog, QWidget {
    background: #1d1d1c;
    color: #f4ead9;
    font-family: "Noto Serif SC";
    font-size: 14px;
    font-weight: 500;
}
QDialog#firstRun { border: 1px solid #59483d; }
QWidget#titleBar {
    background: #242220;
    border-bottom: 1px solid #b65c36;
}
QLabel#panelTitle {
    background: transparent;
    font-size: 17px;
    padding: 0 12px;
}
QLabel#panelStatus { color: #edc4a0; background: transparent; }
QPushButton, QLineEdit {
    background: #282522;
    border: 1px solid #675143;
    border-radius: 3px;
    padding: 6px 10px;
    min-height: 21px;
}
QPushButton:hover, QLineEdit:focus {
    border-color: #df6931;
    background: #332721;
}
QPushButton:disabled { color: #88796c; border-color: #4d4138; }
QPushButton#primary {
    background: #b65c36;
    border: 1px solid #b65c36;
    color: #fdf3e6;
    font-weight: bold;
}
QPushButton#primary:hover { background: #d0693c; border-color: #d0693c; }
QPushButton#primary:disabled { background: #4a3a30; border-color: #4a3a30; color: #88796c; }
QScrollArea { border: 0; background: transparent; }
QWidget#scrollBody { background: transparent; }
QToolButton#characterCard {
    background: #242220;
    border: 1px solid #665345;
    border-radius: 3px;
    padding: 5px;
}
QToolButton#characterCard:hover { border-color: #df6931; background: #332721; }
QToolButton#characterCard:checked {
    border-color: #df6931;
    background: #402a20;
}
QToolButton#characterCard QLabel { background: transparent; }
QScrollBar:vertical { background: #1d1d1c; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: #615349; min-height: 22px; border-radius: 3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QProgressBar {
    border: 1px solid #675143;
    border-radius: 3px;
    background: #282522;
    height: 8px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk { background: #b65c36; border-radius: 2px; }
"""


class TitleBar(QWidget):
    """Drag handle for the frameless window, matching the in-app panels."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)


class CatalogThread(QThread):
    done = Signal(list, str)

    def run(self):
        try:
            self.done.emit(uttu.characters(), "")
        except Exception as error:  # noqa: BLE001
            self.done.emit([], str(error))


class DownloadThread(QThread):
    progress = Signal(str)
    done = Signal(object, str)

    def __init__(self, slug, assets):
        super().__init__()
        self.slug = slug
        self.assets = assets

    def run(self):
        try:
            record = character_assets.install_character(
                self.slug, self.assets, self.assets,
                lambda message: self.progress.emit(message))
            self.done.emit(record, "")
        except Exception as error:  # noqa: BLE001
            self.done.emit(None, str(error))


class IconThread(QThread):
    """Fetch one avatar off the GUI thread; Qt's network objects are fragile
    here because cards are recycled when the search filter changes."""

    loaded = Signal(bytes)

    def __init__(self, url, parent=None):
        super().__init__(parent)
        self.url = url

    def run(self):
        try:
            with uttu.request(self.url) as response:
                self.loaded.emit(response.read())
        except Exception:  # noqa: BLE001 - a missing avatar is not fatal
            self.loaded.emit(b"")


class CharacterCard(QToolButton):
    clicked_slug = Signal(str)

    def __init__(self, name, slug, icon_url, parent=None):
        super().__init__(parent)
        self.slug = slug
        self.setObjectName("characterCard")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(98, 122)
        self.setToolTip(name)

        inner = QWidget()
        inner.setObjectName("cardBody")
        inner.setStyleSheet("background: transparent;")
        inner.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.avatar = QLabel()
        self.avatar.setFixedSize(86, 86)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar.setStyleSheet("background:#2b2724; border-radius:2px;")
        layout.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignHCenter)

        caption = QLabel()
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        caption.setStyleSheet("color:#f4ead9; font-size:12px; background:transparent;")
        caption.setText(caption.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideRight, 84))
        layout.addWidget(caption)

        card_layout = QVBoxLayout(self)
        card_layout.setContentsMargins(5, 5, 5, 5)
        card_layout.addWidget(inner)

        self._icon_thread = None
        if icon_url:
            self._icon_thread = IconThread(icon_url, self)
            self._icon_thread.loaded.connect(self._apply_icon)
            self._icon_thread.start()

        self.clicked.connect(lambda: self.clicked_slug.emit(self.slug))

    def _apply_icon(self, data):
        if not data:
            return
        pixmap = QPixmap()
        if pixmap.loadFromData(data) and not pixmap.isNull():
            self.avatar.setPixmap(pixmap.scaled(
                86, 86, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation))


class FirstCharacter(QDialog):
    """Pick one character from the site and download it."""

    def __init__(self, assets):
        super().__init__()
        self.assets = assets
        icon_path = assets.parent / "1999desk.ico"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.entries = []
        self.cards = []
        self.selected = None
        self.record = None

        self.setWindowTitle("1999DeskPaper")
        self.setObjectName("firstRun")
        self.setStyleSheet(STYLE)
        # Frameless like the in-app panels, and no close button: a character
        # has to be chosen before the desk can start.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        # Stay above whatever the user had open, otherwise the picker opens
        # behind the browser and looks like it never appeared.
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(560, 540)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)

        bar = TitleBar()
        bar.setObjectName("titleBar")
        bar.setFixedHeight(44)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        heading = QLabel("选择你的第一个角色")
        heading.setObjectName("panelTitle")
        heading.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bar_layout.addWidget(heading, 1)
        outer.addWidget(bar)

        layout = QVBoxLayout()
        layout.setContentsMargins(14, 13, 14, 13)
        layout.setSpacing(10)
        outer.addLayout(layout, 1)

        search = QLineEdit()
        search.setPlaceholderText("搜索名字…")
        search.textChanged.connect(self.filter_cards)
        layout.addWidget(search)
        self.search = search

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("scrollBody")
        self.grid = QGridLayout(body)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(8)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.grid_host = self.grid

        self.status = QLabel("正在读取角色列表…")
        self.status.setObjectName("hint")
        layout.addWidget(self.status)

        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.hide()
        layout.addWidget(self.bar)

        row = QHBoxLayout()
        row.addStretch(1)
        self.go = QPushButton("下载并开始")
        self.go.setObjectName("primary")
        self.go.setEnabled(False)
        self.go.clicked.connect(self.primary_action)
        row.addWidget(self.go)
        layout.addLayout(row)

        self.loader = CatalogThread(self)
        self.loader.done.connect(self.catalog_ready)
        self.loader.start()

    def catalog_ready(self, entries, error):
        if error or not entries:
            self.status.setText("读取角色列表失败，请检查网络后重试。")
            self.go.setText("重新加载")
            self.go.setEnabled(True)
            return
        self.entries = entries
        self.build_cards()
        self.status.setText(f"共 {len(entries)} 个角色")
        self.go.setText("下载并开始")
        self.go.setEnabled(bool(self.selected))

    def reload_catalog(self):
        self.go.setText("加载中…")
        self.go.setEnabled(False)
        self.status.setText("正在读取角色列表…")
        self.loader = CatalogThread(self)
        self.loader.done.connect(self.catalog_ready)
        self.loader.start()

    def build_cards(self):
        while self.grid_host.count():
            item = self.grid_host.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cards = []
        columns = 5
        for index, (name, slug, icon) in enumerate(self.entries):
            card = CharacterCard(name, slug, icon)
            card.clicked_slug.connect(self.pick)
            self.grid_host.addWidget(card, index // columns, index % columns)
            self.cards.append(card)

    def filter_cards(self, text):
        key = text.strip().casefold()
        while self.grid_host.count():
            item = self.grid_host.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        columns = 5
        shown = 0
        for card, (name, slug, _icon) in zip(self.cards, self.entries):
            visible = not key or key in name.casefold() or key in slug
            card.setVisible(visible)
            if visible:
                self.grid_host.addWidget(card, shown // columns, shown % columns)
                shown += 1
        if key:
            self.status.setText(f"找到 {shown} 个角色" if shown else "没有匹配的角色")
        else:
            self.status.setText(f"共 {len(self.entries)} 个角色")

    def pick(self, slug):
        self.selected = slug
        for card in self.cards:
            card.setChecked(card.slug == slug)
        self.go.setEnabled(True)

    def keyPressEvent(self, event):
        # Esc must not dismiss the picker; a character has to be chosen.
        if event.key() == Qt.Key.Key_Escape:
            event.ignore()
            return
        super().keyPressEvent(event)

    def reject(self):
        # Ignore close requests while nothing has been chosen.
        if self.record:
            super().reject()

    def primary_action(self):
        if self.selected:
            self.start_download()
        elif not self.entries:
            self.reload_catalog()

    def start_download(self):
        if not self.selected:
            return
        self.go.setEnabled(False)
        self.search.setEnabled(False)
        self.bar.show()
        self.status.setText("正在下载角色…")
        self.worker = DownloadThread(self.selected, self.assets)
        self.worker.progress.connect(lambda m: self.status.setText(m))
        self.worker.done.connect(self.downloaded)
        self.worker.start()

    def downloaded(self, record, error):
        if error or not record:
            self.bar.hide()
            self.go.setEnabled(True)
            self.search.setEnabled(True)
            self.status.setText("下载失败：" + (error or "未知原因") + "，可重试。")
            return
        name, _, icon = next(
            ((name, slug, icon) for name, slug, icon in self.entries if slug == self.selected),
            (self.selected, self.selected, ""),
        )
        record.update(title=name, thumb=icon)
        self.record = record
        self.accept()


def ask_first_character(assets):
    """Show the picker. Returns (slug, record) or (None, None) when skipped."""
    dialog = FirstCharacter(assets)

    # exec() shows the window itself, so raise it on the next tick, once it
    # actually exists on screen. Without this it can open behind the browser
    # and look as though nothing happened.
    def raise_to_front():
        dialog.raise_()
        dialog.activateWindow()

    QTimer.singleShot(0, raise_to_front)
    dialog.exec()
    return dialog.selected, dialog.record
