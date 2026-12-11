import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import sys
import winreg

from PySide6.QtCore import QByteArray, QEvent, QPoint, QSize, Qt, QStandardPaths, QThread, QTimer, QUrl, Slot
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QCursor, QFontDatabase, QIcon, QPainter, QPainterPath, QPixmap

from library import PanelDialog, ResourceLibrary, submit
from audio_settings import AudioFollow, AudioSettings, mouth_options, expression_options
import uttu
import voice
import character_assets
import first_run
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QMenu,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSpinBox, QStyle,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
CHARACTERS = ASSETS / "characters"

# The bundled wallpaper starts in the project root and may later be moved into
# assets/backgrounds. Look in every plausible spot so either layout works.
BACKGROUND_NAMES = ("0xiangzinei.webp", "default-background.webp")
BACKGROUND_SPOTS = (
    ROOT,
    ASSETS,
    ASSETS / "backgrounds",
    ASSETS / "backgrounds" / "1_0",
)


def find_default_background():
    for folder in BACKGROUND_SPOTS:
        for name in BACKGROUND_NAMES:
            candidate = folder / name
            if candidate.is_file():
                return candidate
    return ROOT / BACKGROUND_NAMES[0]
APP_ICON = ASSETS / "1999desk.ico"
STARTUP_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_NAME = "1999DeskPaper"


def first_run_mark():
    """Where the "first launch finished" flag lives.

    Resolved lazily: the app name is set after this module is imported, so the
    standard location is only meaningful once QApplication is configured.
    """
    store = Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppLocalDataLocation))
    return store / "first-run.done"
MODELS = {
    "默认": ("marsha", "312701"),
    "我曾如此宣誓——": ("marsha_insight2", "312702"),
    "不熄的怀抱": ("marsha_312703", "312703"),
    "告慰尘与惘": ("marsha_312704", "312704"),
    "其他 1": ("marsha", "526501"),
}

STYLE = """
QWidget { background: #1c1b1a; color: #e9ded0; font: 14px 'Microsoft YaHei'; }
QPushButton, QToolButton, QComboBox, QLineEdit {
    background: #282624; border: 1px solid #615147; border-radius: 5px;
    padding: 7px 10px;
}
QPushButton:hover, QToolButton:hover, QPushButton:checked {
    border-color: #df6931; background: #3b2921;
}
QPushButton:disabled { color: #86796f; }


QWidget#desktopSettings { background: transparent; }
QPushButton#menuIcon {
    padding: 0; border: 1px solid #bc673f; border-radius: 21px;
    background: rgba(28, 25, 23, 148);
}
QPushButton#menuIcon:hover { background: rgba(82, 46, 30, 194); }
QToolButton { padding: 4px; }
QLabel { padding: 4px; }
"""

DRAWER_WIDTH = 222
VARIANT_HEIGHT = 46

DRAWER_STYLE = """
QWidget#l2dDrawer, QWidget#l2dList, QScrollArea#l2dScroll {
    background: #1d1d1c;
    border: 0;
}
QWidget#l2dDrawer QLabel, QWidget#l2dDrawer QPushButton {
    color: #f4ead9;
    font-family: "Noto Serif SC";
    font-size: 15px;
    font-weight: 500;
}
QWidget#l2dDrawer QLabel#l2dStatus { padding: 8px 16px; font-size: 12px; }
QWidget#l2dDrawer QPushButton#variantRow {
    text-align: left;
    background: #1d1d1c;
    border: 0;
    border-radius: 0;
    border-bottom: 1px solid #d8d0c4;
    padding: 0 16px;
}
QWidget#l2dDrawer QPushButton#variantRow:checked { border-bottom: 2px solid #df6931; }
QWidget#l2dDrawer QPushButton#variantRow:hover, QWidget#l2dDrawer QPushButton#variantRow:focus {
    background: #302a24;
}
QWidget#l2dDrawer QPushButton#l2dAdjust {
    text-align: right;
    background: #222221;
    color: #c7ac91;
    border: 0;
    border-radius: 0;
    font-size: 12px;
    padding: 0 12px;
}
QWidget#l2dDrawer QPushButton#l2dAdjust:hover { color: #fff0db; }
QWidget#l2dDrawer QScrollBar:vertical { background: #1d1d1c; width: 6px; margin: 0; }
QWidget#l2dDrawer QScrollBar::handle:vertical {
    background: #55514b; min-height: 22px; border-radius: 3px;
}
QWidget#l2dDrawer QScrollBar::add-line:vertical,
QWidget#l2dDrawer QScrollBar::sub-line:vertical { height: 0; }
QWidget#l2dDrawer QScrollBar::add-page:vertical,
QWidget#l2dDrawer QScrollBar::sub-page:vertical { background: transparent; }
"""


PANEL_STYLE = """
QDialog, QWidget {
    background: #1d1d1c;
    color: #f4ead9;
    font-family: "Noto Serif SC";
    font-size: 14px;
    font-weight: 500;
}
QDialog#uttuPopup { border: 1px solid #59483d; }
QWidget#panelTitleBar {
    background: #242220;
    border-bottom: 1px solid #b65c36;
}
QLabel#panelTitle {
    background: transparent;
    font-size: 17px;
    padding: 0 12px;
}
QLabel#panelCount { color: #b6a692; }
QLabel#panelStatus { color: #edc4a0; }
QPushButton, QComboBox, QLineEdit, QSpinBox {
    background: #282522;
    border: 1px solid #675143;
    border-radius: 3px;
    padding: 6px 10px;
    min-height: 21px;
}
QPushButton:hover, QComboBox:hover, QLineEdit:focus, QSpinBox:focus,
QToolButton#resourceCard:hover {
    border-color: #df6931;
    background: #332721;
}
QPushButton:disabled { color: #88796c; border-color: #4d4138; }
QSpinBox::up-button, QSpinBox::down-button { width: 19px; border-left: 1px solid #514137; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: #593724; }
QSpinBox::up-arrow { image: url("__POPUP_UI__/spin-up.svg"); width: 10px; height: 8px; }
QSpinBox::down-arrow { image: url("__POPUP_UI__/spin-down.svg"); width: 10px; height: 8px; }

QPushButton#panelClose {
    padding: 0;
    border: 0;
    border-radius: 0;
    background: transparent;
    font-family: "PT Serif";
    font-size: 24px;
}
QPushButton#panelClose:hover { background: #583224; }
QComboBox QAbstractItemView {
    selection-background-color: #67402c;
    border: 1px solid #675143;
}
QToolButton#resourceCard {
    background: #242220;
    border: 1px solid #665345;
    border-radius: 3px;
    padding: 5px;
}
QToolButton#resourceCard:checked {
    border-color: #df6931;
    background: #402a20;
}
QScrollArea { border: 0; }
QScrollBar:vertical { background: #1d1d1c; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: #615349; min-height: 22px; border-radius: 3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""


def interface_styles():
    families = QFontDatabase.families()
    chinese = "Noto Serif SC" if "Noto Serif SC" in families else "SimSun"
    serif = "PT Serif"
    if serif not in families:
        font_id = QFontDatabase.addApplicationFont(str(ASSETS / "fonts" / "PTSerif-Regular.ttf"))
        available = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        serif = available[0] if available else "Georgia"
    ui_path = (ASSETS / "ui").as_posix()
    return tuple(style.replace("Noto Serif SC", chinese).replace("PT Serif", serif)
                 .replace("__POPUP_UI__", ui_path) for style in (DRAWER_STYLE, PANEL_STYLE))


ICON_PATHS = {
    "wallpaper": '<rect x="3.5" y="5" width="17" height="14" rx="1.5"/>'
                 '<path d="m4 16 5-5 3.5 3.5 2.5-2.5 5 5"/><circle cx="15.5" cy="9" r="1"/>',
    "people": '<circle cx="12" cy="8" r="3"/><path d="M5 20c0-4 3-6 7-6s7 2 7 6Z"/>',
    "l2d": '<path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z"/>'
           '<circle cx="12" cy="12" r="2.4"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "open": '<path d="m14.5 5.5-6.5 6.5 6.5 6.5"/>',
    "close": '<path d="m9.5 5.5 6.5 6.5-6.5 6.5"/>',
}


def pin_below_other_apps(window):
    """Keep a tool window out of the taskbar while dropping it off the topmost
    band. Qt.Tool gives us the no-taskbar behaviour but also makes Windows treat
    a parentless tool window as always-on-top, which let the toolbar hover over
    other applications and swallow their clicks."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_APPWINDOW = 0x00040000
        HWND_NOTOPMOST = -2
        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOACTIVATE = 0x0010

        hwnd = int(window.winId())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                            SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
    except Exception:
        pass


def menu_icon(name):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="44" height="44" '
           f'viewBox="0 0 24 24" fill="none" stroke="#efd6b8" stroke-width="1.5" '
           f'stroke-linecap="round" stroke-linejoin="round">{ICON_PATHS[name]}</svg>')
    image = QPixmap()
    image.loadFromData(QByteArray(svg.encode()), "SVG")
    return QIcon(image)


def menu_button(icon, label):
    button = QPushButton(menu_icon(icon), "")
    button.setObjectName("menuIcon")
    button.setFixedSize(42, 42)
    icon_size = 18 if icon == "settings" else 22
    button.setIconSize(QSize(icon_size, icon_size))
    button.setToolTip(label)
    button.setAccessibleName(label)
    return button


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


class DragSpinBox(QSpinBox):
    PIXELS_PER_STEP = 4

    def __init__(self):
        super().__init__()
        self.drag_origin = None
        self.dragging = False
        self.lineEdit().installEventFilter(self)
        self.setToolTip("在数值框内按住左键，左右拖动调整；也可以直接输入。")

    def eventFilter(self, watched, event):
        if watched is self.lineEdit():
            kind = event.type()
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self.drag_origin = (event.globalPosition().x(), self.value())
            elif kind == QEvent.Type.MouseMove and self.drag_origin is not None:
                if event.buttons() & Qt.MouseButton.LeftButton:
                    start, value = self.drag_origin
                    steps = int((event.globalPosition().x() - start) / self.PIXELS_PER_STEP)
                    if steps or self.dragging:
                        if not self.dragging:
                            self.dragging = True
                            watched.setCursor(Qt.CursorShape.SizeHorCursor)
                        watched.deselect()
                        self.setValue(value + steps * self.singleStep())
                        return True
                else:
                    self.finish_drag(watched)
            elif kind in (QEvent.Type.MouseButtonRelease, QEvent.Type.UngrabMouse,
                          QEvent.Type.FocusOut):
                self.finish_drag(watched)
        return super().eventFilter(watched, event)

    def finish_drag(self, editor):
        if self.dragging:
            editor.unsetCursor()
        self.drag_origin = None
        self.dragging = False


def set_app_user_model_id(app_id="1999Desk.Paper"):
    """Give the process its own taskbar identity so Windows shows our icon
    instead of grouping it under the Python interpreter."""
    try:
        shell32 = C.WinDLL("shell32", use_last_error=True)
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = (W.LPCWSTR,)
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = C.c_long
        shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        pass


def acquire_single_instance(name="1999Desk.SingleInstance"):
    """Claim the single-instance slot.

    Returns (server, None) when this process is the first instance, or
    (None, socket) when another instance already owns the slot (the socket has
    already been told to bring the existing window forward).
    """
    # Retry briefly: a sibling launched at the same moment may still be binding.
    for attempt in range(6):
        probe = QLocalSocket()
        probe.connectToServer(name)
        if probe.waitForConnected(300):
            probe.write(b"activate")
            probe.flush()
            probe.waitForBytesWritten(300)
            probe.disconnectFromServer()
            return None, probe
        server = QLocalServer()
        if server.listen(name):
            return server, None
        # listen failed: either a live server owns it, or a stale file exists.
        if attempt == 0:
            QLocalServer.removeServer(name)
        QThread.msleep(120)
    return None, None


def desktop_host():
    user = C.WinDLL("user32", use_last_error=True)
    user.FindWindowW.argtypes = (W.LPCWSTR, W.LPCWSTR)
    user.FindWindowW.restype = W.HWND
    user.FindWindowExW.argtypes = (W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)
    user.FindWindowExW.restype = W.HWND
    user.SendMessageTimeoutW.argtypes = (
        W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, C.c_void_p,
    )
    progman = user.FindWindowW("Progman", None)
    if not progman:
        return None
    user.SendMessageTimeoutW(progman, 0x052C, 0, 0, 2, 1000, None)
    if user.FindWindowExW(progman, None, "SHELLDLL_DefView", None):
        child = user.FindWindowExW(progman, None, "WorkerW", None)
        if child:
            return child
    window = None
    while True:
        window = user.FindWindowExW(None, window, None, None)
        if not window:
            return None
        if user.FindWindowExW(window, None, "SHELLDLL_DefView", None):
            return user.FindWindowExW(None, window, "WorkerW", None)


def attach_to_desktop(widget, geometry):
    host = desktop_host()
    if not host:
        return False
    user = C.WinDLL("user32", use_last_error=True)
    user.SetParent.argtypes = (W.HWND, W.HWND)
    user.SetParent.restype = W.HWND
    user.GetWindowLongW.argtypes = (W.HWND, C.c_int)
    user.SetWindowLongW.argtypes = (W.HWND, C.c_int, W.LONG)
    hwnd = int(widget.winId())
    style = user.GetWindowLongW(hwnd, -16)
    user.SetWindowLongW(hwnd, -16, W.LONG((style & ~0x80000000) | 0x40000000))
    C.set_last_error(0)
    user.SetParent(hwnd, host)
    if C.get_last_error():
        user.SetWindowLongW(hwnd, -16, style)
        return False
    widget.setGeometry(geometry)
    return True


def startup_command():
    command_shell = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
    return f'"{command_shell}" /d /s /c ""{ROOT / "launch.bat"}""'


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_KEY) as key:
            command, _ = winreg.QueryValueEx(key, STARTUP_NAME)
    except FileNotFoundError:
        return False
    return command == startup_command()


def set_startup(enabled):
    if enabled:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, STARTUP_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, STARTUP_NAME, 0, winreg.REG_SZ, startup_command())
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, STARTUP_NAME)
        except FileNotFoundError:
            pass


class DesktopClicks:
    DESKTOP_CLASSES = {"Progman", "WorkerW", "SHELLDLL_DefView", "SysListView32"}

    def __init__(self, desk):
        self.desk = desk
        self.press = None
        self.was_down = False
        self.user = C.WinDLL("user32")
        self.user.GetAsyncKeyState.argtypes = (C.c_int,)
        self.user.GetAsyncKeyState.restype = C.c_short
        self.user.GetForegroundWindow.restype = W.HWND
        self.user.GetCursorPos.argtypes = (C.POINTER(W.POINT),)
        self.user.WindowFromPoint.argtypes = (W.POINT,)
        self.user.WindowFromPoint.restype = W.HWND
        self.user.GetAncestor.argtypes = (W.HWND, W.UINT)
        self.user.GetAncestor.restype = W.HWND
        self.user.GetClassNameW.argtypes = (W.HWND, W.LPWSTR, C.c_int)
        self.timer = QTimer(desk)
        self.timer.timeout.connect(self.poll)
        self.timer.start(20)

    def accepts_pointer(self):
        if QApplication.activeModalWidget():
            return False
        point = W.POINT()
        if not self.user.GetCursorPos(C.byref(point)):
            return False
        under_cursor = self.user.WindowFromPoint(point)
        foreground = self.user.GetForegroundWindow()
        if not under_cursor or not foreground:
            return False
        root = self.user.GetAncestor(under_cursor, 2)
        if not root:
            return False
        if not self.desk.attached:
            return root == foreground == int(self.desk.winId())
        names = set()
        for window in (root, foreground):
            name = C.create_unicode_buffer(128)
            self.user.GetClassNameW(window, name, len(name))
            names.add(name.value)
        return names <= self.DESKTOP_CLASSES

    def poll(self):
        down = bool(self.user.GetAsyncKeyState(1) & 0x8000)
        if down == self.was_down:
            return
        self.was_down = down
        point = self.desk.stage.mapFromGlobal(QCursor.pos())
        if down:
            self.press = point if self.desk.stage.rect().contains(point) else None
            return
        press, self.press = self.press, None
        if (press is not None and self.desk.stage.rect().contains(point)
                and (point - press).manhattanLength() <= QApplication.startDragDistance()
                and self.accepts_pointer()):
            self.desk.interact_at(point.x(), point.y())


class Desk(QWidget):
    default_wallpaper = find_default_background()
    character_assets = CHARACTERS
    builtin_models = MODELS
    # Portrait shown on marsha's card: use the bundled variant thumbnail when
    # present, otherwise fall back to the default variant stem.
    builtin_portrait = CHARACTERS / "l2d" / "l2d-thumbs" / f"{MODELS['默认'][1]}.webp"

    def __init__(self, preview):
        super().__init__()
        self.desktop_screen = QApplication.primaryScreen()
        self.screen_area = self.desktop_screen.geometry()
        self.variant_request = None
        self.framing_preview = None
        self.last_actions = {}
        self.last_voices = {}
        self.warmed_stems = set()
        self.store = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation
        ))
        self.store.mkdir(parents=True, exist_ok=True)
        self.backgrounds = ASSETS / "backgrounds"
        self.state_file = self.store / "scene.json"
        try:
            self.state = json.loads(self.state_file.read_text(encoding="utf-8"))
            if not isinstance(self.state, dict):
                self.state = {}
        except (ValueError, OSError):
            self.state = {}

        # Pin the bundled background as the starting wallpaper so a first run
        # does not come up with an empty stage.
        fallback_background = find_default_background()
        if not self.state.get("wallpaper") and fallback_background.is_file():
            self.state["wallpaper"] = str(fallback_background)

        app_icon = QIcon(str(APP_ICON))
        if app_icon.isNull() or not APP_ICON.is_file():
            app_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        QApplication.instance().setWindowIcon(app_icon)
        self.setWindowIcon(app_icon)
        self.setWindowTitle("1999DeskPaper")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.stage = QWebEngineView(self)
        self.stage.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.stage.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        self.stage.loadFinished.connect(self.update_stage)
        self.stage.setUrl(QUrl.fromLocalFile(str(ROOT / "stage.html")))
        # Top-level Tool window, as before. Parenting it to the stage turned it
        # into a 54x54 child widget hidden under the web view, so it must stay
        # parentless. pin_below_other_apps() drops it off the topmost band once
        # it is shown, which is what made it hover over other applications.
        self.menu = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.menu.setObjectName("desktopSettings")
        self.menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.menu.setStyleSheet(STYLE)
        layout = QVBoxLayout(self.menu)
        layout.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        bar.setSpacing(3)
        bar.addStretch(1)
        self.actions = []
        for icon, label, callback in (
            ("wallpaper", "壁纸", self.choose_wallpaper),
            ("people", "人物", self.choose_character),
            ("l2d", "L2D", self.toggle_drawer),
            ("settings", "设置", self.open_audio_settings),
        ):
            button = menu_button(icon, label)
            button.clicked.connect(callback)
            bar.addWidget(button)
            button.hide()
            self.actions.append(button)
        self.toggle = menu_button("open", "展开设置")
        self.toggle.clicked.connect(self.toggle_menu)
        bar.addWidget(self.toggle)
        layout.addLayout(bar)
        self.drawer = QWidget()
        self.drawer.setObjectName("l2dDrawer")
        self.drawer.setFixedWidth(DRAWER_WIDTH)
        drawer_qss, self.panel_style = interface_styles()
        self.drawer.setStyleSheet(drawer_qss)
        drawer = QVBoxLayout(self.drawer)
        drawer.setContentsMargins(0, 0, 0, 0)
        drawer.setSpacing(0)

        self.drawer_scroll = QScrollArea()
        self.drawer_scroll.setObjectName("l2dScroll")
        self.drawer_scroll.setWidgetResizable(True)
        self.drawer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rows = QWidget()
        rows.setObjectName("l2dList")
        self.drawer_layout = QVBoxLayout(rows)
        self.drawer_layout.setContentsMargins(0, 0, 0, 0)
        self.drawer_layout.setSpacing(0)
        self.drawer_scroll.setWidget(rows)
        drawer.addWidget(self.drawer_scroll)
        self.drawer_status = QLabel()
        self.drawer_status.setObjectName("l2dStatus")
        self.drawer_status.setWordWrap(True)
        self.drawer_status.hide()
        drawer.addWidget(self.drawer_status)
        self.drawer_adjust = QPushButton("调整构图")
        self.drawer_adjust.setObjectName("l2dAdjust")
        self.drawer_adjust.setFixedHeight(31)
        self.drawer_adjust.clicked.connect(self.adjust_framing)
        drawer.addWidget(self.drawer_adjust)

        layout.addWidget(self.drawer, 0, Qt.AlignmentFlag.AlignRight)
        self.drawer.hide()
        self.tray = QSystemTrayIcon(app_icon, self)
        tray_menu = QMenu()
        self.startup_action = tray_menu.addAction("开机自启动")
        self.startup_action.setCheckable(True)
        self.startup_action.triggered.connect(self.toggle_startup)
        tray_menu.aboutToShow.connect(self.refresh_startup_action)
        self.refresh_startup_action()
        tray_menu.addAction("退出", QApplication.instance().quit)
        self.tray.setContextMenu(tray_menu)
        self.tray_menu = tray_menu
        self.tray.show()

        self.setGeometry(self.screen_area)
        self.attached = not preview and attach_to_desktop(self, self.screen_area)
        if not self.attached:
            self.setWindowTitle("1999DeskPaper · 预览")
            self.setWindowFlags(Qt.WindowType.Window)
            self.resize(1100, 650)
        self.show()
        self.show_menu()
        self.desktop_screen.availableGeometryChanged.connect(self.update_stage)
        self.click_input = DesktopClicks(self)
        preferences = self.state.get("desktop_audio")
        self.audio_follow = AudioFollow(self, preferences if isinstance(preferences, dict) else {})
        self.audio_follow.level_changed.connect(self.send_audio_level)
        self.audio_follow.changed.connect(self.save_audio_settings)
        self.stage.loadFinished.connect(self.audio_follow.send)
        QApplication.instance().aboutToQuit.connect(self.audio_follow.close)
        self.audio_follow.start()
        self.preload_voices(self.state.get('character', 'marsha'))
        self.preload_interactions()

    def resizeEvent(self, event):
        self.stage.setGeometry(self.rect())
        super().resizeEvent(event)

    def closeEvent(self, event):
        QApplication.instance().quit()
        super().closeEvent(event)

    def refresh_startup_action(self):
        try:
            self.startup_action.setChecked(startup_enabled())
        except OSError:
            self.startup_action.setChecked(False)

    def toggle_startup(self, enabled):
        try:
            set_startup(enabled)
        except OSError:
            self.tray.showMessage("1999Desk", "无法更新开机自启动，请重试。")
        self.refresh_startup_action()

    def show_menu(self):
        self.menu.show()
        self.position_menu()

    def position_menu(self):
        self.menu.layout().activate()
        self.menu.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        self.menu.move(area.right() - self.menu.width() - 18, area.top() + 18)
        # Re-assert after moving: a move can put the window back on top.
        pin_below_other_apps(self.menu)

    def toggle_menu(self):
        expanding = self.actions[0].isHidden()
        for button in self.actions:
            button.setVisible(expanding)
        if not expanding:
            self.drawer.hide()
        self.toggle.setIcon(menu_icon("close" if expanding else "open"))
        self.toggle.setToolTip("收起设置" if expanding else "展开设置")
        self.toggle.setAccessibleName("收起设置" if expanding else "展开设置")
        self.position_menu()

    def save_scene(self):
        temporary = self.state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.state_file)
        self.update_stage()

    @Slot()
    @Slot(bool)
    def update_stage(self, ready=True):
        if not ready:
            return
        fallback_background = find_default_background()
        background = Path(self.state.get("wallpaper") or fallback_background)
        if not background.is_file():
            background = fallback_background
        bottom_inset = max(
            0, self.desktop_screen.geometry().bottom()
            - self.desktop_screen.availableGeometry().bottom()
        ) if self.attached else 0
        scene = {
            "wallpaper": QUrl.fromLocalFile(str(background)).toString() if background.is_file() else "",
            "bottomInset": bottom_inset,
        }
        stem = self.current_stem()
        if stem:
            if self.framing_preview and self.framing_preview[0] == stem:
                scene["framing"] = self.framing_preview[1]
            else:
                scene["framing"] = self.state.get("framing", {}).get(stem, {})
            for folder in (CHARACTERS / "l2d" / "cubism" / stem, CHARACTERS / "l2d" / "spine" / stem,
                           CHARACTERS / "l2d" / "models" / stem):
                manifest = folder / f"{stem}.model3.json"
                if not manifest.is_file():
                    manifest = folder / f"{stem}.skel"
                if manifest.is_file():
                    scene["model"] = QUrl.fromLocalFile(str(manifest)).toString()
                    break
        self.stage.page().runJavaScript("window.setScene?.(" + json.dumps(scene) + ")")
        self.last_audio_mouth = None
        self.audio_follow.send()

    def preload_voices(self, slug):
        if slug and slug != "marsha":
            submit(lambda: voice.voice_pack(slug, CHARACTERS, CHARACTERS), lambda _pack, _error: None)

    def preload_interactions(self):
        stem = self.current_stem()
        if not stem or stem in self.warmed_stems:
            return
        if (CHARACTERS / "l2d" / "spine" / stem / f"{stem}.skel").is_file() or (
                CHARACTERS / "l2d" / "models" / stem / f"{stem}.skel").is_file():
            return
        self.warmed_stems.add(stem)
        slug = self.state.get("character", "marsha")

        def warm():
            uttu.preload_interaction_motions(stem, CHARACTERS, CHARACTERS)
            if slug in ("marsha", "sentinel"):
                for mood in voice.EXPRESSION_MOTIONS:
                    voice.voice_expression(stem, mood, CHARACTERS, CHARACTERS)
                    voice.facial_expression(stem, mood, CHARACTERS, CHARACTERS)

        def warmed(_result, error):
            if error:
                self.warmed_stems.discard(stem)

        submit(warm, warmed)

    def interact_at(self, x, y):
        def clicked(raw):
            if not raw:
                return
            request = json.loads(raw)
            slug = self.state.get("character", "marsha")
            stem = self.current_stem()
            if not request or not stem or not slug:
                return

            action = None
            line = None
            if not request["spine"]:
                try:
                    action = uttu.interaction_motion(
                        stem, CHARACTERS, CHARACTERS, self.last_actions.get(stem)
                    )
                except OSError:
                    pass
            try:
                line = voice.choose_voice(
                    slug, stem, CHARACTERS, CHARACTERS, self.last_voices.get(stem), allow_download=False
                )
            except (OSError, ValueError):
                pass
            if action:
                self.last_actions[stem] = action.name
            sound = None
            if line:
                path, transcript, _ = line
                self.last_voices[stem] = path.name
                sound = {
                    "url": QUrl.fromLocalFile(str(path)).toString(),
                    "text": transcript,
                    "mood": voice.voice_mood(slug, transcript, CHARACTERS),
                }
                if sound["mood"] and not request["spine"]:
                    try:
                        sound["pose"] = voice.voice_expression(
                            stem, sound["mood"], CHARACTERS, CHARACTERS, allow_download=False
                        )
                    except (OSError, ValueError):
                        pass
                    try:
                        sound["face"] = voice.facial_expression(
                            stem, sound["mood"], CHARACTERS, CHARACTERS, allow_download=False
                        )
                    except (OSError, ValueError):
                        pass
            motion_url = QUrl.fromLocalFile(str(action)).toString() if action else None
            payload = json.dumps([request["token"], motion_url, sound])
            self.stage.page().runJavaScript(f"window.playCharacterAction?.(...{payload})")

        script = f"JSON.stringify(window.clickCharacter?.({x}, {y}) ?? null)"
        self.stage.page().runJavaScript(script, clicked)

    def current_stem(self):
        character = self.state.get("character", "marsha")
        selected = self.state.get("model")
        stem = MODELS[selected][1] if character == "marsha" and selected in MODELS else selected
        return stem if character and isinstance(stem, str) and stem.isdigit() else None

    def adjust_framing(self):
        stem = self.current_stem()
        if not stem:
            return
        saved = self.state.get("framing", {}).get(stem, {})
        dialog = PanelDialog(self, "调整这套造型的构图")
        form = QFormLayout()
        dialog.body.addLayout(form)
        controls = {}
        defaults = {"x": 0, "y": 0, "scale": 100}
        for key, label, low, high in (
            ("x", "左右（负值向左）", -45, 45),
            ("y", "上下（负值向上）", -55, 55),
            ("scale", "缩放", 50, 200),
        ):
            control = DragSpinBox()
            control.setRange(low, high)
            control.setSuffix("%")
            control.setValue(saved.get(key, defaults[key]))
            controls[key] = control
            form.addRow(label, control)

        def values():
            return {key: control.value() for key, control in controls.items()}

        def preview():
            self.framing_preview = (stem, values())
            self.update_stage()

        for control in controls.values():
            control.valueChanged.connect(preview)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel |
            QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        reset = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        reset.setText("恢复默认")

        def restore():
            for key, control in controls.items():
                control.setValue(defaults[key])

        reset.clicked.connect(restore)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        dialog.adjustSize()
        area = self.menu.screen().availableGeometry()
        anchor = self.drawer.mapToGlobal(QPoint(self.drawer.width(), self.drawer.height()))
        x = max(area.left(), min(anchor.x() - dialog.width(), area.right() + 1 - dialog.width()))
        y = max(area.top(), min(anchor.y() + 12, area.bottom() + 1 - dialog.height()))
        dialog.move(x, y)
        result = dialog.exec()
        self.framing_preview = None
        if result == QDialog.DialogCode.Accepted:
            saved_framing = self.state.setdefault("framing", {})
            if values() == defaults:
                saved_framing.pop(stem, None)
            else:
                saved_framing[stem] = values()
            self.save_scene()
        else:
            self.update_stage()
        dialog.deleteLater()

    def apply_wallpaper(self, path):
        self.state["wallpaper"] = str(path)
        self.save_scene()

    @Slot(bool, float)
    def send_audio_level(self, active, level):
        stem = self.current_stem()
        choice = self.audio_follow.config["mouths"].get(stem, "")
        mouth = mouth_options(stem, str(CHARACTERS)).get(choice, ("", {}))[1]
        face_choice = self.audio_follow.config["expressions"].get(stem, "")
        face = expression_options(stem, str(CHARACTERS)).get(face_choice, ("", []))[1]
        signature = (stem, choice, face_choice)
        changed = getattr(self, "last_audio_mouth", None) != signature
        self.last_audio_mouth = signature
        payload = json.dumps([active, level, mouth if changed else None, face if changed else None])
        self.stage.page().runJavaScript(f"window.updateDesktopAudio?.(...{payload})")

    def save_audio_settings(self):
        self.state["desktop_audio"] = dict(self.audio_follow.config)
        self.save_scene()

    def open_audio_settings(self):
        dialog = AudioSettings(self, self.audio_follow)
        dialog.exec()
        dialog.refresh_timer.stop()
        if not self.audio_follow.config["enabled"]:
            self.audio_follow.close()
        dialog.deleteLater()

    def choose_wallpaper(self):
        ResourceLibrary(self).exec()

    def choose_character(self):
        ResourceLibrary(self, people=True).exec()

    def use_character(self, slug):
        self.state["character"] = slug
        if slug == "marsha":
            selected = "默认"
        elif slug:
            selected = self.state["characters"][slug]["default"]
        else:
            selected = None
        self.select_model(selected)
        self.preload_voices(slug)

    def select_model(self, name):
        self.variant_request = None
        self.state["model"] = name
        self.save_scene()
        self.preload_interactions()
        if self.drawer.isVisible():
            self.populate_drawer()
            self.position_menu()

    def populate_drawer(self):
        self.variant_rows = {}
        scrollbar = self.drawer_scroll.verticalScrollBar()
        previous_scroll = scrollbar.value()
        while self.drawer_layout.count():
            self.drawer_layout.takeAt(0).widget().deleteLater()
        self.drawer_status.hide()
        selected = self.state.get("model")
        character = self.state.get("character", "marsha")
        self.drawer_scroll.setVisible(bool(selected and character))
        self.drawer_adjust.setVisible(bool(selected and character))
        if not selected or not character:
            self.drawer_status.setText("请先选择人物")
            self.drawer_status.show()
            return
        if character == "marsha":
            variants = [(name, name, model[1]) for name, model in MODELS.items()]
            built_in = {stem for _, _, stem in variants}
            installed = self.state.get("characters", {}).get(character, {}).get("variants", ())
            variants.extend((uttu.variant_title(name, stem), stem, stem)
                            for name, stem in installed if stem not in built_in)
        else:
            record = self.state["characters"][character]
            variants = [(uttu.variant_title(name, ident), ident, ident)
                        for name, ident in record["variants"]]
        max_rows = min(6, max(1, (self.desktop_screen.availableGeometry().height() - 195)
                               // VARIANT_HEIGHT))
        self.drawer_scroll.setFixedHeight(min(max_rows, max(1, len(variants))) * VARIANT_HEIGHT)
        for name, ident, stem in variants:
            button = QPushButton(name)
            button.setObjectName("variantRow")
            button.setFixedHeight(VARIANT_HEIGHT)
            button.setIconSize(QSize(28, 28))
            button.setToolTip(name)
            self.variant_rows[stem] = button
            self.load_variant_icon(stem, button)
            button.setCheckable(True)
            button.setChecked(ident == selected)
            button.clicked.connect(
                lambda checked=False, value=ident, control=button:
                self.apply_variant(character, value, control)
            )
            self.drawer_layout.addWidget(button)
        self.drawer_layout.activate()
        scrollbar.setValue(previous_scroll)

    def load_variant_icon(self, stem, button):
        bundled = CHARACTERS / "l2d" / "l2d-thumbs" / f"{stem}.webp"
        cached = CHARACTERS / "l2d" / "l2d-thumbs" / bundled.name
        for path in (bundled, cached):
            if path.is_file():
                button.setIcon(variant_icon(path))
                if not button.icon().isNull():
                    return
        button.setIcon(menu_icon("people"))

        def ready(path, error):
            if not error and self.variant_rows.get(stem) is button:
                button.setIcon(variant_icon(path))

        url = f"{uttu.ART}/headicon_small/{stem}.webp"
        submit(lambda: uttu.download(url, cached), ready)

    def apply_variant(self, character, ident, button):
        if character == "marsha" and ident in MODELS:
            self.select_model(ident)
            return
        request = self.variant_request = object()
        button.setEnabled(False)
        button.setText("正在下载…")

        def finished(path, error):
            if self.variant_request is not request or self.state.get("character") != character:
                return
            self.variant_request = None
            if error:
                self.populate_drawer()
                self.drawer_status.setText("造型下载失败，可重试")
                self.drawer_status.show()
                self.position_menu()
            else:
                self.select_model(ident)

        submit(lambda: uttu.variant_resource(ident, CHARACTERS), finished)

    def toggle_drawer(self):
        opening = self.drawer.isHidden()
        if opening:
            self.populate_drawer()
        self.drawer.setVisible(opening)
        self.position_menu()


def ensure_runtime_ready(attempts=4):
    """Fetch the browser runtimes on first launch without blocking silently.

    Shows a small window with a progress bar. A failed download is retried a
    few times on its own before giving up. Returns True when every runtime is
    in place.
    """
    if character_assets.runtime_present(CHARACTERS):
        return True

    from time import sleep

    window = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                     | Qt.WindowType.WindowStaysOnTopHint)
    window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    window.setFixedSize(380, 150)
    panel = QWidget(window)
    panel.setObjectName("runtimeCard")
    panel.setGeometry(0, 0, 380, 150)
    panel.setStyleSheet(
        "#runtimeCard { background:#1d1d1c; border:1px solid #59483d; border-radius:4px; }"
        "QLabel { color:#f4ead9; font-family:'Noto Serif SC'; font-size:13px;"
        "  background:transparent; }"
        "QLabel#rtTitle { color:#edc4a0; font-family:'Noto Serif SC'; font-size:15px;"
        "  background:#242220; border-bottom:1px solid #b65c36; padding:0 12px; }"
        "QLabel#rtHint { color:#b6a692; font-family:'Noto Serif SC'; font-size:11px; }"
        "QProgressBar {"
        "  border:1px solid #675143; border-radius:3px; background:#282522;"
        "  height:8px; text-align:center; color:transparent;"
        "}"
        "QProgressBar::chunk { background:#b65c36; border-radius:2px; }"
    )
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    title = QLabel("正在准备角色运行库")
    title.setObjectName("rtTitle")
    title.setFixedHeight(40)
    title.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    layout.addWidget(title)

    body = QVBoxLayout()
    body.setContentsMargins(16, 12, 16, 14)
    body.setSpacing(8)
    layout.addLayout(body)

    status = QLabel("即将开始下载…")
    status.setWordWrap(True)
    body.addWidget(status)

    bar = QProgressBar()
    bar.setRange(0, 100)
    bar.setValue(0)
    body.addWidget(bar)

    hint = QLabel("首次启动需要下载约 1.4 MB，仅此一次")
    hint.setObjectName("rtHint")
    body.addWidget(hint)

    area = QApplication.primaryScreen().availableGeometry()
    window.move(area.center().x() - 190, area.center().y() - 75)
    window.show()

    def pump():
        QApplication.processEvents()

    for attempt in range(1, attempts + 1):
        def report(message, current=attempt):
            prefix = "" if current == 1 else f"第 {current} 次尝试 · "
            status.setText(prefix + message)
            pump()

        def progress(done, total):
            bar.setValue(int(done * 100 / total) if total else 100)
            pump()

        try:
            bar.setValue(0)
            character_assets.download_runtime(CHARACTERS, report, progress)
            status.setText("运行库已就绪")
            bar.setValue(100)
            pump()
            QApplication.processEvents()
            window.close()
            return True
        except (OSError, ValueError):
            if attempt >= attempts:
                break
            bar.setValue(0)
            hint.setText(f"第 {attempt} 次下载失败，{2 * attempt} 秒后自动重试…")
            pump()
            # Sleep in slices so the window keeps repainting while we wait.
            for _ in range(2 * attempt * 10):
                QApplication.processEvents()
                sleep(0.1)
            hint.setText("首次启动需要下载约 1.4 MB，仅此一次")

    window.close()
    return False


if __name__ == "__main__":
    set_app_user_model_id()
    app = QApplication(sys.argv)
    app.setApplicationName("1999Desk")
    app.setQuitOnLastWindowClosed(False)

    server, existing = acquire_single_instance()
    if existing is not None or server is None:
        # Another instance is already running; it has been asked to come forward.
        sys.exit(0)

    if not ensure_runtime_ready():
        QMessageBox.warning(
            None, "1999Desk",
            "角色运行库下载失败，角色将无法显示。\n\n"
            "请检查网络后重新启动，或按 README 的「可选角色运行库」手动放置。",
        )

    # First run: let the user pick a character instead of assuming one.
    mark = first_run_mark()
    picked, picked_record = None, None
    if not mark.is_file():
        picked, picked_record = first_run.ask_first_character(CHARACTERS)

    desk = Desk("--preview" in sys.argv)

    if picked:
        if picked_record:
            desk.state.setdefault("characters", {})[picked] = picked_record
        desk.use_character(picked)
        desk.save_scene()
        # Only record the picker as done once a character was actually chosen,
        # otherwise a launch that never showed it would suppress it forever.
        try:
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.write_text("1", encoding="utf-8")
        except OSError:
            pass

    def activated():
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            connection.readAll()
            connection.disconnectFromServer()
        if desk.isMinimized():
            desk.showNormal()
        desk.raise_()
        desk.activateWindow()
        desk.show_menu()

    server.newConnection.connect(activated)
    sys.exit(app.exec())


