import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import desk_diagnostics as diagnostics
import sys
import winreg
import time
import random

from PySide6.QtCore import QTranslator, QAbstractNativeEventFilter, QBuffer, QIODevice, QByteArray, QElapsedTimer, QEvent, QPoint, QSize, Qt, QStandardPaths, QThread, QTimer, QUrl, Slot
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QCursor, QFontDatabase, QIcon, QPainter, QPixmap

from library import MAX_ROTATION_MINUTES, PanelDialog, ResourceLibrary, submit, PanelCombo, is_video_wallpaper, variant_icon
from audio_settings import AudioFollow, AudioSettings, mouth_options, expression_options
import uttu
import voice
import character_assets
import first_run
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QComboBox, QApplication, QDialog, QFormLayout, QHBoxLayout, QLabel, QMenu,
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
    ASSETS / "backgrounds" / "backgrounds" / "1_0",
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
    background: #1d1d1c;
    color: #ede5d8;
    border: 1px solid #814323;
    border-radius: 6px;
    padding: 7px 12px;
    min-height: 21px;
    font-size: 15px;
    font-weight: 600;
}
QComboBox::drop-down { border: 0; background: transparent; width: 18px; }
QLineEdit { font-weight: 500; selection-background-color: #854323; }
QPushButton:pressed { background: #412a1e; border-color: #df6931; }
QPushButton:hover, QComboBox:hover, QLineEdit:focus, QSpinBox:focus,
QToolButton#resourceCard:hover {
    border-color: #df6931;
    background: #332721;
}
QPushButton:disabled { color: #ab9e90; border-color: #814323; background: #1d1d1c; }
QSpinBox::up-button, QSpinBox::down-button { width: 19px; border-left: 1px solid #514137; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: #593724; }
QSpinBox::up-arrow { image: url("__POPUP_UI__/spin-up.svg"); width: 10px; height: 8px; }
QSpinBox::down-arrow { image: url("__POPUP_UI__/spin-down.svg"); width: 10px; height: 8px; }

QPushButton#panelClose {
    padding: 0;
    border: 0;
    border-radius: 0;
    background: transparent;
    color: #ede5d8;
}
QPushButton#panelClose:hover { background: #583224; color: #fff5e8; }
QPushButton#panelClose:pressed { background: #412a1e; }
QComboBox QAbstractItemView {
    selection-background-color: #67402c;
    border: 1px solid #675143;
}
QToolButton#resourceCard {
    background: #1d1d1c;
    border: 1px solid #814323;
    border-radius: 6px;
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
    serif = "PT Serif" if "PT Serif" in families else "Georgia"
    if serif == "Georgia" and (ASSETS / "fonts" / "PTSerif-Regular.ttf").is_file():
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


def pin_above_desktop(menu):
    """Place the non-activating toolbar immediately above Explorer's icon layer."""
    user = C.WinDLL("user32")
    user.FindWindowExW.argtypes = (W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)
    user.FindWindowExW.restype = W.HWND
    user.GetWindow.argtypes = (W.HWND, W.UINT)
    user.GetWindow.restype = W.HWND
    user.SetWindowPos.argtypes = (W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)
    hwnd = int(menu.winId())
    for kind in ("Progman", "WorkerW"):
        host = None
        while True:
            host = user.FindWindowExW(None, host, kind, None)
            if not host:
                break
            if not user.FindWindowExW(host, None, "SHELLDLL_DefView", None):
                continue
            above = user.GetWindow(host, 3)  # GW_HWNDPREV
            if above != hwnd:
                # Preserve size, position, activation and owner order.
                user.SetWindowPos(hwnd, above, 0, 0, 0, 0, 0x0013 | 0x0200)
            return


def menu_icon(name, *, icon_path=None):
    path = ICON_PATHS[name] if icon_path is None else icon_path
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="44" height="44" '
           f'viewBox="0 0 24 24" fill="none" stroke="#efd6b8" stroke-width="1.5" '
           f'stroke-linecap="round" stroke-linejoin="round">{path}</svg>')
    image = QPixmap()
    image.loadFromData(QByteArray(svg.encode()), "SVG")
    return QIcon(image)


def menu_button(icon, label, *, icon_path=None):
    button = QPushButton(menu_icon(icon, icon_path=icon_path), "")
    button.setObjectName("menuIcon")
    button.setFixedSize(42, 42)
    icon_size = 18 if icon == "settings" else 22
    button.setIconSize(QSize(icon_size, icon_size))
    button.setAccessibleName(label)
    return button


class DragSpinBox(QSpinBox):
    PIXELS_PER_STEP = 4

    def __init__(self):
        super().__init__()
        self.drag_origin = None
        self.dragging = False
        self.lineEdit().installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.lineEdit() and self.isEnabled() and not self.isReadOnly():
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


def current_virtual_desktop():
    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\VirtualDesktops"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as desktops:
            return winreg.QueryValueEx(desktops, "CurrentVirtualDesktop")[0]
    except OSError:
        return None


def desktop_host(*, create=True):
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
    if create:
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


def attach_to_desktop(widget, geometry, host=None):
    host = host or desktop_host()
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
    error = C.get_last_error()
    user.GetParent.argtypes = (W.HWND,)
    user.GetParent.restype = W.HWND
    if error or user.GetParent(hwnd) != host:
        user.SetWindowLongW(hwnd, -16, style)
        diagnostics.event("桌面宿主连接异常", f"SetParent WinError {error} | 目标父窗口匹配 {user.GetParent(hwnd) == host}")
        return False
    widget.setGeometry(geometry)
    return True


def startup_command(*, legacy=False):
    command_shell = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
    argument = "" if legacy else " --autostart"
    return f'"{command_shell}" /d /s /c ""{ROOT / "launch.bat"}"{argument}"' 


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_KEY) as key:
            command, _ = winreg.QueryValueEx(key, STARTUP_NAME)
    except FileNotFoundError:
        return False
    return command in (startup_command(), startup_command(legacy=True))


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


class SystemPowerStatus(C.Structure):
    _fields_ = [("ac_line_status", C.c_ubyte), ("battery_flag", C.c_ubyte),
                ("battery_percent", C.c_ubyte), ("system_status_flag", C.c_ubyte),
                ("battery_life_time", W.DWORD), ("battery_full_life_time", W.DWORD)]


class ForegroundMonitor(C.Structure):
    _fields_ = [("size", W.DWORD), ("screen", W.RECT), ("work", W.RECT), ("flags", W.DWORD)]


class DesktopClicks:
    DESKTOP_CLASSES = {"Progman", "WorkerW", "SHELLDLL_DefView", "SysListView32"}

    def __init__(self, desk):
        self.desk = desk
        self.press = None
        self.was_down = False
        self.user = C.WinDLL("user32")
        self.user.GetAsyncKeyState.argtypes = (C.c_int,)
        self.user.GetAsyncKeyState.restype = C.c_short
        self.kernel = C.WinDLL("kernel32")
        self.kernel.OpenProcess.argtypes = (W.DWORD, W.BOOL, W.DWORD)
        self.kernel.OpenProcess.restype = W.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = (
            W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
        self.kernel.CloseHandle.argtypes = (W.HANDLE,)
        self.kernel.GetSystemPowerStatus.argtypes = (C.POINTER(SystemPowerStatus),)
        self.foreground_process_id = None
        self.foreground_process_name = ""
        self.user.GetForegroundWindow.restype = W.HWND
        self.user.GetCursorPos.argtypes = (C.POINTER(W.POINT),)
        self.user.WindowFromPoint.argtypes = (W.POINT,)
        self.user.WindowFromPoint.restype = W.HWND
        self.user.GetAncestor.argtypes = (W.HWND, W.UINT)
        self.user.GetAncestor.restype = W.HWND
        self.user.GetClassNameW.argtypes = (W.HWND, W.LPWSTR, C.c_int)
        self.user.GetWindowThreadProcessId.argtypes = (W.HWND, C.POINTER(W.DWORD))
        self.user.IsZoomed.argtypes = self.user.IsIconic.argtypes = self.user.IsWindowVisible.argtypes = (W.HWND,)
        self.user.MonitorFromWindow.argtypes = (W.HWND, W.DWORD)
        self.user.MonitorFromWindow.restype = W.HANDLE
        self.user.GetMonitorInfoW.argtypes = (W.HANDLE, C.POINTER(ForegroundMonitor))
        self.user.GetWindowRect.argtypes = (W.HWND, C.POINTER(W.RECT))
        self.user.GetWindowLongW.argtypes = (W.HWND, C.c_int)
        self.enum_windows_callback = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        self.user.EnumWindows.argtypes = (self.enum_windows_callback, W.LPARAM)
        self.dwm = C.WinDLL("dwmapi")
        self.dwm.DwmGetWindowAttribute.argtypes = (W.HWND, W.DWORD, C.c_void_p, W.DWORD)
        self.timer = QTimer(desk)
        self.timer.timeout.connect(self.poll)
        self.timer.start(20)

    def battery_saver_active(self):
        status = SystemPowerStatus()
        return bool(self.kernel.GetSystemPowerStatus(C.byref(status)) and status.system_status_flag == 1)

    def shell_surface(self, pid, window_class):
        if pid != self.foreground_process_id:
            self.foreground_process_id = pid
            self.foreground_process_name = ""
            process = self.kernel.OpenProcess(0x1000, False, pid)
            if process:
                try:
                    path = C.create_unicode_buffer(32768)
                    length = W.DWORD(len(path))
                    if self.kernel.QueryFullProcessImageNameW(process, 0, path, C.byref(length)):
                        self.foreground_process_name = Path(path.value).name.casefold()
                finally:
                    self.kernel.CloseHandle(process)
        if self.foreground_process_name in {"startmenuexperiencehost.exe", "searchhost.exe", "searchui.exe", "searchapp.exe"}:
            return True
        return window_class in {"multitaskingviewframe", "taskviewframe"} or (
            self.foreground_process_name in {"explorer.exe", "shellexperiencehost.exe", "shellhost.exe"}
            and window_class in {"windows.ui.core.corewindow", "xamlexplorerhostislandwindow",
                                 "foregroundstaging", "windows.ui.composition.desktopwindowcontentbridge"}
        )

    def foreground_kind(self):
        u = self.user
        hwnd = u.GetForegroundWindow()
        # Minimizing the last app can leave Windows with no active HWND or focus on the taskbar.
        if not hwnd:
            return "desktop"
        name = C.create_unicode_buffer(128)
        u.GetClassNameW(hwnd, name, len(name))
        u.GetShellWindow.restype = W.HWND
        u.GetDesktopWindow.restype = W.HWND
        if name.value in self.DESKTOP_CLASSES or hwnd in (u.GetShellWindow(), u.GetDesktopWindow()):
            return "desktop"
        if not self.desk.attached and hwnd == int(self.desk.winId()):
            return "desktop"
        if name.value in {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}:
            return "desktop"
        if name.value in {"#32768", "tooltips_class32"}:
            return None
        pid = W.DWORD()
        u.GetWindowThreadProcessId(hwnd, C.byref(pid))
        if u.IsIconic(hwnd) or not u.IsWindowVisible(hwnd):
            return "desktop"
        if not pid.value or pid.value == os.getpid():
            return None
        if self.shell_surface(pid.value, name.value.casefold()):
            return "shell"
        monitor = u.MonitorFromWindow(hwnd, 2)
        # Only the foreground window can trigger a rotation. A maximized window
        # behind it still counts for the character visibility rule below.
        if self.is_maximized(hwnd, monitor):
            return "fullscreen"
        if self.has_maximized_window(monitor):
            return "maximized"
        return "window"

    def is_maximized(self, hwnd, monitor):
        return self.user.IsZoomed(hwnd) or self.covers_screen(hwnd, monitor)

    def covers_screen(self, hwnd, monitor):
        # Borderless fullscreen windows need not have WS_MAXIMIZE.
        rect, info = W.RECT(), ForegroundMonitor()
        info.size = C.sizeof(info)
        if not (monitor and self.user.GetWindowRect(hwnd, C.byref(rect))
                and self.user.GetMonitorInfoW(monitor, C.byref(info))):
            return False
        bounds = info.screen
        return (rect.left <= bounds.left and rect.top <= bounds.top
                and rect.right >= bounds.right and rect.bottom >= bounds.bottom)

    def has_maximized_window(self, monitor):
        if not monitor:
            return False
        u = self.user
        found = False

        @self.enum_windows_callback
        def visit(hwnd, _):
            nonlocal found
            if (not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd)
                    or u.GetWindowLongW(hwnd, -20) & (0x80 | 0x08000000)
                    or u.MonitorFromWindow(hwnd, 2) != monitor):
                return True
            pid = W.DWORD()
            u.GetWindowThreadProcessId(hwnd, C.byref(pid))
            if not pid.value or pid.value == os.getpid():
                return True
            name = C.create_unicode_buffer(128)
            u.GetClassNameW(hwnd, name, len(name))
            if name.value in self.DESKTOP_CLASSES or name.value in {
                "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "#32768", "tooltips_class32",
            }:
                return True
            if not self.is_maximized(hwnd, monitor):
                return True
            # DWM cloaks windows on other virtual desktops.
            cloaked = W.DWORD()
            if self.dwm.DwmGetWindowAttribute(hwnd, 14, C.byref(cloaked), C.sizeof(cloaked)) == 0 and cloaked.value:
                return True
            found = True
            return False

        u.EnumWindows(visit, 0)
        return found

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
            owner = getattr(self.desk, "owner", self.desk)
            if owner.menu_hidden_by_hold:
                diagnostics.event("桌面单击恢复菜单")
                owner.show_menu()
                return
            self.desk.interact_at(point.x(), point.y())


def desktop_picture(screen):
    """Read Windows' per-monitor wallpaper without modifying desktop settings."""
    from desktop_audio import guid, Interface, ole, PTR, OUT
    clsid = guid("C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD")
    iid = guid("B92B56A9-8B55-4E14-9A89-0199BBB6F93B")
    pointer = PTR()
    if ole.CoCreateInstance(C.byref(clsid), None, 23, C.byref(iid), C.byref(pointer)) < 0:
        return ""
    api = Interface(pointer)
    def text_at(index, kind, arg):
        out = PTR()
        try:
            if api.call(index, (kind, OUT), arg, C.byref(out)) >= 0 and out:
                return C.wstring_at(out)
            return ""
        finally:
            if out:
                ole.CoTaskMemFree(out)
    try:
        g = screen.geometry()
        for index in range(api.scalar(6, W.UINT)):
            name = text_at(5, W.UINT, index)
            rect = W.RECT()
            if name and api.call(7, (W.LPCWSTR, C.POINTER(W.RECT)), name, C.byref(rect)) == 0:
                if (rect.left, rect.top) == (g.x(), g.y()):
                    path = text_at(4, W.LPCWSTR, name)
                    return QUrl.fromLocalFile(path).toString() if path and Path(path).is_file() else ""
        return ""
    except OSError:
        return ""
    finally:
        api.call(2, result=W.ULONG)


def windows_background(screen):
    color = C.windll.user32.GetSysColor(1)
    rgb = [color >> shift & 255 for shift in (0, 8, 16)]
    url = desktop_picture(screen)
    if not url and screen == QApplication.primaryScreen():
        path = C.create_unicode_buffer(32768)
        if C.windll.user32.SystemParametersInfoW(0x0073, len(path), path, 0):
            if path.value and Path(path.value).is_file():
                url = QUrl.fromLocalFile(path.value).toString()
    return {"url": url, "color": "rgb(%d,%d,%d)" % tuple(rgb)}


def position_hosted(window, screen, *, restore=False):
    # Windows uses physical client coordinates after SetParent, Qt uses logical sizes.
    user = C.WinDLL("user32")
    user.GetParent.argtypes = (W.HWND,)
    user.GetParent.restype = W.HWND
    user.ScreenToClient.argtypes = (W.HWND, C.POINTER(W.POINT))
    user.SetWindowPos.argtypes = (W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)
    hwnd = int(window.winId())
    host = user.GetParent(hwnd)
    g = screen.geometry()
    corner = W.POINT(g.x(), g.y())
    if host and user.ScreenToClient(host, C.byref(corner)):
        scale = screen.devicePixelRatio()
        # Restore the child above the host background without activating it.
        flags = 0x0050 if restore else 0x0014
        user.SetWindowPos(hwnd, None, corner.x, corner.y,
                          round(g.width()*scale), round(g.height()*scale), flags)


class CharacterOverlay(QWidget):
    def __init__(self, screen, owner):
        from PySide6.QtGui import QColor
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowTransparentForInput
                            | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.view.page().setBackgroundColor(QColor(0, 0, 0, 0))
        self.view.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.ready = False
        self.active = False
        self.owner = owner
        self.setWindowOpacity(0)
        self.view.loadFinished.connect(self.loaded)
        url = QUrl.fromLocalFile(str(ROOT / "stage.html"))
        url.setQuery("overlay=1")
        self.view.setUrl(url)

    def resizeEvent(self, event):
        self.view.setGeometry(self.rect())
        super().resizeEvent(event)

    def paintEvent(self, event):
        # Replace stale alpha in the backing store before painting the web view.
        with QPainter(self) as painter:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(event.rect(), Qt.GlobalColor.transparent)

    def loaded(self, ok):
        self.ready = ok
        diagnostics.event("置顶页面就绪" if ok else "置顶页面加载失败")
        if ok:
            self.owner.update_stage()


def character_view(window):
    overlay = getattr(window, "character_overlay", None)
    return overlay.view if overlay and overlay.active else window.stage


def remove_overlay(window):
    overlay = getattr(window, "character_overlay", None)
    if overlay:
        window.character_overlay = None
        overlay.hide()
        overlay.deleteLater()


class SecondDesktop(QWidget):
    def __init__(self, owner, screen):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.owner = owner
        self.desktop_screen = screen
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.stage = QWebEngineView(self)
        self.stage.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.stage.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        self.ready = False
        self.problem = "加载中"
        self.attached = attach_to_desktop(self, screen.geometry())
        if not self.attached:
            self.problem = "桌面挂载失败"
            return
        self.stage.loadFinished.connect(self.loaded)
        self.stage.renderProcessTerminated.connect(self.terminated)
        self.stage.setUrl(QUrl.fromLocalFile(str(ROOT / "stage.html")))
        self.show()
        position_hosted(self, screen)
        self.click_input = DesktopClicks(self)

    def loaded(self, ok):
        self.ready = ok
        self.problem = "" if ok else "页面加载失败"
        if ok and self.owner.second is self:
            self.owner.last_audio_mouth = None
            self.owner.update_stage()

    def terminated(self, status, code):
        self.ready = False
        self.problem = f"渲染进程终止 {status.name} {code}"

    def resizeEvent(self, event):
        self.stage.setGeometry(self.rect())
        super().resizeEvent(event)

    def interact_at(self, x, y):
        self.owner.interact_at(x, y, self.stage)


class DesktopResumeListener(QAbstractNativeEventFilter):
    def __init__(self, desk):
        super().__init__()
        self.desk = desk
        self.suspended = False

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            event = W.MSG.from_address(int(message))
            # Windows broadcasts to multiple windows. Handle each suspend only once.
            if event.message == 0x0218:  # WM_POWERBROADCAST
                if event.wParam == 0x0004 and not self.suspended:  # PBT_APMSUSPEND
                    self.suspended = True
                    self.desk.resume_timer.stop()
                    if self.desk.rotation_mode() == "resume":
                        self.desk.rotate_outfit()
                elif event.wParam in (0x0007, 0x0012):
                    self.suspended = False
                    self.desk.resume_timer.start()
            elif event.message == 0x0016 and event.wParam and not (event.lParam & 0x80000001):
                # WM_ENDSESSION: confirmed shutdown/restart, excluding logoff and app updates.
                self.desk.prepare_shutdown_rotation()
        return False, 0


class Desk(QWidget):
    max_placed_people = 3
    make_menu_button = staticmethod(menu_button)
    default_wallpaper = find_default_background()
    character_assets = CHARACTERS
    builtin_models = MODELS
    # Portrait shown on marsha's card: use the bundled variant thumbnail when
    # present, otherwise fall back to the default variant stem.
    builtin_portrait = CHARACTERS / "l2d" / "l2d-thumbs" / f"{MODELS['默认'][1]}.webp"

    def __init__(self, preview):
        super().__init__()
        self.second = None
        self.foreground_kind = "desktop"
        self.in_fullscreen = None
        self.person_mode = "show"
        self.edit_secondary = False
        self.desktop_screen = QApplication.primaryScreen()
        self.screen_area = self.desktop_screen.geometry()
        self.variant_request = None
        self.framing_preview = None
        self.binding_preview = None
        self.outfit_preview = None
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

        rotation = self.state.get("character_rotation")
        if isinstance(rotation, dict) and rotation.get("mode") == "desktop":
            rotation["mode"] = "fullscreen"
        self.enforce_placement_limit()
        self.last_rotation = float("-inf")

        try:
            uttu.migrate_wallpapers(self.backgrounds, self.state)
        except OSError:
            import logging
            logging.exception("迁移壁纸目录失败")
        self.default_wallpaper = find_default_background()
        # Pin the bundled background as the starting wallpaper so a first run
        # does not come up with an empty stage.
        fallback_background = find_default_background()
        if not self.state.get("wallpaper") and fallback_background.is_file():
            self.state["wallpaper"] = str(fallback_background)

        self.start_rotation()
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
        self.stage_problem = ""
        self.stage.loadFinished.connect(self.record_stage_load)
        self.stage.renderProcessTerminated.connect(self.record_stage_exit)
        self.stage.loadFinished.connect(self.update_stage)
        self.stage.setUrl(QUrl.fromLocalFile(str(ROOT / "stage.html")))
        self.menu = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.menu.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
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
        self.menu_hidden_by_hold = False
        self.hold_elapsed = QElapsedTimer()
        self.hold_timer = QTimer(self)
        self.hold_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.hold_timer.setSingleShot(True)
        self.hold_timer.timeout.connect(self.update_menu_hold)
        self.toggle.pressed.connect(self.start_menu_hold)
        self.toggle.released.connect(self.cancel_menu_hold)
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
        self.drawer_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.drawer_layout.setSpacing(0)
        self.drawer_scroll.setWidget(rows)
        self.drawer_character_bar = QWidget(self.drawer)
        self.drawer_character_bar.setFixedHeight(40)
        self.drawer_character_row = QHBoxLayout(self.drawer_character_bar)
        self.drawer_character_row.setContentsMargins(0, 0, 0, 4)
        self.drawer_character_row.setSpacing(0)
        self.drawer_character_widgets = {self.drawer_character_bar}
        self.drawer_character_bar.installEventFilter(self)
        self.drawer_character_bar.hide()
        drawer.addWidget(self.drawer_character_bar)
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
        # Refresh entries created before launch-at-login could be distinguished.
        try:
            if startup_enabled():
                set_startup(True)
        except OSError as error:
            diagnostics.failed("自启动配置更新失败", error)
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
        self.layout_timer = QTimer(self)
        self.layout_timer.setSingleShot(True)
        self.layout_timer.setInterval(300)
        self.layout_timer.timeout.connect(self.sync_screens)
        self.system_timer = QTimer(self)
        self.system_timer.timeout.connect(self.refresh_system_background)
        self.system_timer.start(15000)
        if self.attached:
            self.desktop_id = current_virtual_desktop()
            self.host_clock = QElapsedTimer()
            self.host_clock.start()
            self.host_check_running = False
            self.pending_desktop_switch = False
            self.host_candidate = None
            self.host_stable_after = 0
            self.host_timer = QTimer(self)
            self.host_timer.timeout.connect(self.check_desktop_host)
            self.host_timer.start(1000)
            self.ui_heartbeat = QElapsedTimer()
            self.ui_heartbeat.start()
            self.ui_timer = QTimer(self)
            self.ui_timer.timeout.connect(self.measure_ui_delay)
            self.ui_timer.start(100)
        app = QApplication.instance()
        self.recovery_generation = 0
        self.resume_timer = QTimer(self)
        self.resume_timer.setSingleShot(True)
        self.resume_timer.setInterval(250)
        self.resume_timer.timeout.connect(self.recover_desktop_display)
        self.rotation_timer = QTimer(self)
        self.rotation_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.rotation_timer.timeout.connect(self.rotate_outfit)
        self.rotation_pending = False
        self.configure_rotation()
        self.resume_listener = DesktopResumeListener(self)
        app.installNativeEventFilter(self.resume_listener)
        app.aboutToQuit.connect(lambda: app.removeNativeEventFilter(self.resume_listener))
        app.screenAdded.connect(self.watch_screen)
        app.screenRemoved.connect(self.queue_layout)
        app.primaryScreenChanged.connect(self.queue_layout)
        for screen in app.screens():
            self.watch_screen(screen)
        self.click_input = DesktopClicks(self)
        self.mode_timer = QTimer(self)
        self.mode_timer.timeout.connect(self.check_person_mode)
        self.mode_timer.start(200)
        self.check_person_mode()
        if self.attached:
            self.menu_layer_timer = QTimer(self)
            self.menu_layer_timer.timeout.connect(self.sync_menu_layer)
            self.menu_layer_timer.start(350)
            app.focusWindowChanged.connect(self.sync_menu_layer)
        preferences = self.state.get("desktop_audio")
        self.audio_follow = AudioFollow(self, preferences if isinstance(preferences, dict) else {})
        self.audio_follow.level_changed.connect(self.send_audio_level)
        self.audio_follow.changed.connect(self.save_audio_settings)
        self.stage.loadFinished.connect(self.audio_follow.send)
        QApplication.instance().aboutToQuit.connect(self.audio_follow.close)
        from desk_plugins import Plugins
        self.plugins = Plugins(self, bar)
        self.audio_follow.start()
        submit(lambda: voice.backfill_voice_categories(CHARACTERS, self.store / "voice-category-cache"),
               lambda _result, error: diagnostics.failed("语音分类同步失败", error) if error else None)
        self.preload_voices(self.state.get('character', 'marsha'))
        self.preload_interactions()
        for slug, model in self.placed_people().items():
            if slug != self.state.get("character"):
                self.preload_voices(slug)
                self.preload_interactions(slug, self.model_stem(slug, model))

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

    def start_menu_hold(self):
        self.hold_elapsed.start()
        self.hold_timer.start(180)

    def cancel_menu_hold(self):
        self.hold_timer.stop()
        self.toggle.setText("")
        self.toggle.setIcon(menu_icon("open" if self.actions[0].isHidden() else "close"))

    def update_menu_hold(self):
        if not self.toggle.isDown():
            self.cancel_menu_hold()
            return
        elapsed = self.hold_elapsed.elapsed()
        if elapsed < 3000:
            self.toggle.setIcon(QIcon())
            self.toggle.setText(str(3 - elapsed // 1000))
            self.hold_timer.start(1000 - elapsed % 1000)
            return
        self.toggle.setDown(False)
        self.cancel_menu_hold()
        diagnostics.event("菜单长按隐藏")
        self.menu_hidden_by_hold = True
        # Ignore the release of this hold on both desktop click monitors.
        for window in (self, self.second):
            if window and hasattr(window, "click_input"):
                window.click_input.press = None
                window.click_input.was_down = True
        self.menu.hide()

    def show_menu(self):
        self.menu_hidden_by_hold = False
        self.menu.show()
        self.position_menu()

    def sync_menu_layer(self, *_):
        if self.attached and self.menu.isVisible():
            pin_above_desktop(self.menu)

    def position_menu(self):
        self.menu.layout().activate()
        self.menu.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        self.menu.move(area.right() - self.menu.width() - 18, area.top() + 18)
        self.sync_menu_layer()

    def toggle_menu(self):
        expanding = self.actions[0].isHidden()
        for button in self.actions:
            button.setVisible(expanding)
        if not expanding:
            self.drawer.hide()
        self.toggle.setIcon(menu_icon("close" if expanding else "open"))
        self.toggle.setAccessibleName("收起设置" if expanding else "展开设置")
        self.position_menu()

    def measure_ui_delay(self):
        interval = self.ui_heartbeat.restart()
        if interval >= 240:
            diagnostics.event("主线程定时器延迟", f"{interval - 100} ms")

    def check_desktop_host(self, *, manual=False):
        if self.host_check_running:
            return
        self.host_check_running = True
        started = self.host_clock.elapsed()
        try:
            self.inspect_desktop_host(started, manual)
        finally:
            elapsed = self.host_clock.elapsed() - started
            if elapsed >= 100:
                diagnostics.event("桌面挂载检查耗时", f"{elapsed} ms")
            self.host_check_running = False

    def inspect_desktop_host(self, now, manual):
        desktop_id = current_virtual_desktop()
        switched = desktop_id is not None and desktop_id != self.desktop_id
        if desktop_id is not None:
            self.desktop_id = desktop_id
        if switched:
            diagnostics.event("虚拟桌面切换")
            self.pending_desktop_switch = True
        user = C.WinDLL("user32")
        user.GetParent.argtypes = (W.HWND,)
        user.GetParent.restype = W.HWND
        user.IsWindowVisible.argtypes = (W.HWND,)
        user.IsWindow.argtypes = (W.HWND,)
        host = desktop_host(create=False)
        if not host or not user.IsWindowVisible(host):
            self.host_candidate = None
            return
        if switched or host != self.host_candidate:
            self.host_candidate = host
            self.host_stable_after = now + 350
            if not manual:
                QTimer.singleShot(400, self, self.check_desktop_host)
                return
        if not manual and now < self.host_stable_after:
            return
        restored = False
        for window in (self, self.second):
            if not window or not window.attached or window.desktop_screen not in QApplication.screens():
                continue
            label = "主屏" if window is self else "副屏"
            hwnd = int(window.winId())
            parent = user.GetParent(hwnd)
            if parent != host:
                if getattr(window, "last_host_target", None) != host or switched or manual:
                    window.host_attempts = 0
                    window.retry_host_at = 0
                    window.last_host_target = host
                if now < window.retry_host_at:
                    continue
                if not user.IsWindow(hwnd):
                    # Only recreate a Qt handle after Windows confirms the old one is gone.
                    diagnostics.event("桌面原窗口句柄失效", label)
                    window.destroy(True, True)
                    window.create()
                    hwnd = int(window.winId())
                if not user.IsWindow(hwnd) or not attach_to_desktop(window, window.desktop_screen.geometry(), host):
                    window.host_attempts += 1
                    delay = min(30000, 1000 * 2 ** min(5, window.host_attempts - 1))
                    window.retry_host_at = self.host_clock.elapsed() + delay
                    diagnostics.event("桌面重新挂载失败", f"{label} | 句柄有效 {bool(user.IsWindow(hwnd))} | 下次重试 {delay} ms")
                    continue
            elif not self.pending_desktop_switch and user.IsWindowVisible(hwnd) and window.isVisible():
                window.host_attempts = 0
                window.retry_host_at = 0
                continue
            window.host_attempts = 0
            window.retry_host_at = 0
            window.show()
            position_hosted(window, window.desktop_screen, restore=True)
            window.stage.show()
            window.stage.page().setVisible(True)
            window.stage.update()
            restored = True
        self.pending_desktop_switch = False
        if restored:
            diagnostics.event("桌面窗口恢复")
            self.update_stage()
            QTimer.singleShot(500, self, self.sync_screens)

    def recover_desktop_display(self, *, manual=False):
        self.recovery_generation += 1
        generation = self.recovery_generation
        diagnostics.event("桌面显示恢复开始", "手动" if manual else "休眠唤醒")
        for delay in (0, 1000, 3000, 5000):
            QTimer.singleShot(delay, self, lambda delay=delay:
                              self.recheck_desktop_display(generation, delay, manual))

    def recheck_desktop_display(self, generation, delay, manual):
        if generation != self.recovery_generation:
            return
        if self.attached:
            self.check_desktop_host(manual=manual)
            self.sync_screens()
        for window in (self, self.second):
            if window is None:
                continue
            overlay = getattr(window, "character_overlay", None)
            self.recover_view(window, window.stage, window, generation, delay, manual)
            if overlay:
                overlay.setGeometry(window.desktop_screen.geometry())
                self.recover_view(overlay, overlay.view, window, generation, delay, manual)

    def recover_view(self, owner, view, window, generation, delay, manual):
        view.setGeometry(owner.rect())
        view.page().setVisible(view.isVisible())
        view.update()
        reload_if_needed = delay == 5000 or (manual and delay == 1000)
        def still_current():
            if generation != self.recovery_generation or window not in (self, self.second):
                return False
            return owner is window or getattr(window, "character_overlay", None) is owner

        if not reload_if_needed:
            if delay == 0 and view.width() > 1:
                # Give Chromium two distinct widget sizes even when the display mode did not change.
                view.resize(view.width() - 1, view.height())

                def restore_size():
                    if still_current():
                        view.setGeometry(owner.rect())
                        view.page().runJavaScript("window.desktopRenderMetrics?.(true)")

                QTimer.singleShot(50, self, restore_size)
            else:
                view.page().runJavaScript("window.desktopRenderMetrics?.(false)")
            return

        pending = True

        def complete(raw):
            nonlocal pending
            if not pending:
                return
            pending = False
            if not still_current() or not view.isVisible():
                return
            overlay = owner is not window
            try:
                info = json.loads(raw or "{}")
                width = view.width()
                height = view.height()
                dpr = view.devicePixelRatioF()
                healthy = (abs(info["width"] - width) <= 2 and abs(info["height"] - height) <= 2
                           and abs(info["dpr"] - dpr) < 0.05 and info["canvasFits"])
            except (ValueError, TypeError, KeyError):
                healthy = False
            if healthy and not (manual and delay == 1000):
                return
            diagnostics.event("桌面渲染页面重载", ("置顶层" if overlay else "桌面层"))
            if overlay:
                remove_overlay(window)
                self.update_stage()
            elif not view.page().isLoading():
                view.reload()

        view.page().runJavaScript("window.desktopRenderMetrics?.(false)", complete)
        QTimer.singleShot(1000, self, lambda: complete(None))

    def refresh_system_background(self):
        for window, key in ((self, "show_wallpaper"), (self.second, "second_show_wallpaper")):
            if window and not self.state.get(key, True) and window.desktop_screen in QApplication.screens():
                background = windows_background(window.desktop_screen)
                window.stage.page().runJavaScript("window.setSystemBackground?.(" + json.dumps(background) + ")")

    def queue_layout(self, *_):
        self.layout_timer.start()

    def watch_screen(self, screen):
        screen.geometryChanged.connect(self.queue_layout)
        screen.availableGeometryChanged.connect(self.queue_layout)
        screen.logicalDotsPerInchChanged.connect(self.queue_layout)
        self.queue_layout()

    def sync_screens(self):
        primary = QApplication.primaryScreen()
        if not primary or not self.attached:
            return
        self.desktop_screen = primary
        self.screen_area = primary.geometry()
        position_hosted(self, primary)
        self.position_menu()
        target = next((s for s in QApplication.screens() if s != primary), None)
        if target and "second_wallpaper" not in self.state:
            self.state["second_wallpaper"] = self.state.get("wallpaper", "")
        if self.second and (self.second.desktop_screen is not target or not self.second.attached):
            old, self.second = self.second, None
            if hasattr(old, "click_input"):
                old.click_input.timer.stop()
            remove_overlay(old)
            old.hide()
            old.deleteLater()
        if target:
            if not self.second:
                self.second = SecondDesktop(self, target)
            elif self.second.attached:
                position_hosted(self.second, target)
        self.update_stage()

    def wallpaper_video_volume(self, path):
        volumes = self.state.get("wallpaper_video_volumes", {})
        value = volumes.get(str(path.resolve()), 100) if isinstance(volumes, dict) else 100
        return max(0, min(100, value)) if isinstance(value, int) else 0

    def preview_video_wallpaper_volume(self, path, volume):
        target = path.resolve()
        for window in (self, self.second):
            if window is None:
                continue
            url = getattr(window, "video_wallpaper_url", "")
            if not url or Path(QUrl(url).toLocalFile()).resolve() != target:
                continue
            window.video_wallpaper_volume = volume / 100
            output = getattr(window, "video_wallpaper_audio", None)
            if output:
                output.setVolume(window.video_wallpaper_volume)
            args = json.dumps([url, volume])
            window.stage.page().runJavaScript(f"window.previewWallpaperVideoVolume?.(...{args})")

    def sync_wallpaper_video(self, window, scene):
        url = scene["wallpaper"] if scene.get("wallpaperVideo") and not scene["hideWallpaper"] else ""
        window.video_wallpaper_volume = scene.get("wallpaperVideoVolume", 0) / 100
        output = getattr(window, "video_wallpaper_audio", None)
        if output:
            output.setVolume(window.video_wallpaper_volume)
        if getattr(window, "video_wallpaper_url", "") == url:
            return
        window.video_wallpaper_url = url
        player = getattr(window, "video_wallpaper_player", None)
        if player:
            player.stop()
            player.setSource(QUrl())
        if not url:
            return

        def check(attempt=0):
            if window.video_wallpaper_url != url:
                return

            def result(status):
                if window.video_wallpaper_url != url or status == "playing":
                    return
                if status == "failed" or attempt == 5:
                    self.start_decoded_wallpaper(window, url)
                else:
                    QTimer.singleShot(450, window, lambda: check(attempt + 1))

            window.stage.page().runJavaScript("window.videoWallpaperStatus?.(" + json.dumps(url) + ")", result)

        QTimer.singleShot(400, window, check)

    def start_decoded_wallpaper(self, window, url):
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink

        player = getattr(window, "video_wallpaper_player", None)
        if player is None:
            player = window.video_wallpaper_player = QMediaPlayer(window)
            output = window.video_wallpaper_audio = QAudioOutput(player)
            player.setAudioOutput(output)
            sink = QVideoSink(player)
            player.setVideoSink(sink)
            clock = QElapsedTimer()
            clock.start()
            pending = False

            def frame_ready(frame):
                nonlocal pending
                source = window.video_wallpaper_url
                if not source or player.source() != QUrl(source) or not frame.isValid():
                    return
                if pending or clock.elapsed() < 41:
                    return
                clock.restart()
                image = frame.toImage()
                if image.isNull():
                    return
                buffer = QBuffer()
                buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                if not image.save(buffer, "JPEG", 95):
                    return
                encoded = bytes(buffer.data().toBase64()).decode("ascii")
                args = json.dumps([source, "data:image/jpeg;base64," + encoded])
                pending = True

                def delivered(_result):
                    nonlocal pending
                    pending = False

                window.stage.page().runJavaScript(f"window.presentDecodedWallpaper?.(...{args})", delivered)

            sink.videoFrameChanged.connect(frame_ready)
            player.errorOccurred.connect(lambda *_: diagnostics.event("视频壁纸解码失败"))
            player.setLoops(-1)
        window.video_wallpaper_audio.setVolume(window.video_wallpaper_volume)
        player.setSource(QUrl(url))
        player.play()

    def present_scene(self, window, scene):
        self.sync_wallpaper_video(window, scene)
        window.last_scene = scene
        window.scene_revision = getattr(window, "scene_revision", 0) + 1
        revision = window.scene_revision
        overlay = getattr(window, "character_overlay", None)
        pin = self.state.get("character_topmost") and scene.get("model")
        if pin and not overlay:
            overlay = CharacterOverlay(window.desktop_screen, self)
            window.character_overlay = overlay
            overlay.show()

        def send(view, data):
            view.page().runJavaScript("window.setScene?.(" + json.dumps(data) + ")")

        background = dict(scene, characterHidden=True)
        background.pop("model", None)
        background.pop("companions", None)
        if pin and overlay.ready:
            overlay.setGeometry(window.desktop_screen.geometry())
            send(overlay.view, dict(scene, overlayOnly=True))
            if overlay.active:
                send(window.stage, background)
                return
            send(window.stage, scene)
        else:
            send(window.stage, scene)
            if not overlay or pin:
                return
            if not overlay.active or not scene.get("model"):
                remove_overlay(window)
                return

        # Keep the previous character visible until the replacement has painted.
        destination = overlay.view if pin else window.stage
        def current():
            return (window.scene_revision == revision
                    and getattr(window, "character_overlay", None) is overlay)

        def check_frame(attempt=0):
            if not current():
                return
            def complete(rendered):
                if not current():
                    return
                if rendered:
                    if pin:
                        diagnostics.event("置顶接管成功", "主屏" if window is self else "副屏")
                        overlay.active = True
                        overlay.setWindowOpacity(1)
                        send(window.stage, background)
                    else:
                        diagnostics.event("取消置顶交接完成", "主屏" if window is self else "副屏")
                        remove_overlay(window)
                    self.last_audio_mouth = None
                    self.audio_follow.send()
                elif attempt < 100:
                    QTimer.singleShot(100, self, lambda: check_frame(attempt + 1))
                else:
                    diagnostics.event("人物交接超时", "置顶" if pin else "返回桌面")
                    remove_overlay(window)
            destination.page().runJavaScript(
                "window.paintedModel === " + json.dumps(scene["model"]), complete)
        check_frame()

    def wallpaper_layout(self, prefix, path):
        layouts = self.state.setdefault(prefix + "wallpaper_layouts", {})
        legacy = self.state.pop(prefix + "wallpaper_layout", None)
        if legacy:
            selected = self.state.get(prefix + "wallpaper") or self.default_wallpaper
            layouts.setdefault(str(Path(selected).resolve()), legacy)
        return layouts.get(str(path.resolve()), {})

    def check_person_mode(self):
        rules = self.state.get("person_modes", {})
        if not isinstance(rules, dict):
            rules = {}
        foreground = self.click_input.foreground_kind()
        if foreground and foreground != "shell":
            entered_fullscreen = self.in_fullscreen is False and foreground == "fullscreen"
            self.in_fullscreen = foreground == "fullscreen"
            self.foreground_kind = "maximized" if self.in_fullscreen else foreground
            if entered_fullscreen and self.rotation_mode() == "fullscreen":
                self.rotate_outfit()
        self.person_shell_open = foreground == "shell"
        self.person_battery_saver = self.click_input.battery_saver_active()
        preview = getattr(self, "person_rule_preview", None)
        kind = preview or self.foreground_kind
        if not preview and self.person_battery_saver:
            kind = "battery_saver"
        elif not preview and kind == "desktop" and self.person_shell_open:
            kind = "window"
        mode = rules.get(kind, "freeze" if kind == "battery_saver" else "show")
        if mode not in ("freeze", "hide"):
            mode = "show"
        if mode == self.person_mode:
            return
        self.person_mode = mode
        script = "window.setPersonMode?.(" + json.dumps(mode) + ")"
        for window in (self, self.second):
            if window:
                window.stage.page().runJavaScript(script)
                overlay = getattr(window, "character_overlay", None)
                if overlay:
                    overlay.view.page().runJavaScript(script)

    def set_person_rule(self, kind, mode):
        if not isinstance(self.state.get("person_modes"), dict):
            self.state["person_modes"] = {}
        self.state["person_modes"][kind] = mode
        self.person_rule_preview = kind
        self.check_person_mode()
        self.save_scene()

    def display_option(self, key, value):
        diagnostics.event("显示设置变更", f"{key}={value}")
        self.state[key] = value
        self.save_scene()

    def save_scene(self):
        self.write_scene()
        self.update_stage()

    def write_scene(self):
        temporary = self.state_file.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self.state_file)
        except OSError as error:
            diagnostics.failed("配置保存失败", error)
            raise

    @Slot()
    @Slot(bool)
    def update_stage(self, ready=True):
        if not ready or not QApplication.primaryScreen():
            return
        self.desktop_screen = QApplication.primaryScreen()
        fallback_background = find_default_background()
        background = self.binding_preview or Path(self.state.get("wallpaper") or fallback_background)
        if not background.is_file():
            background = fallback_background
        bottom_inset = max(
            0, self.desktop_screen.geometry().bottom()
            - self.desktop_screen.availableGeometry().bottom()
        ) if self.attached else 0
        scene = {
            "wallpaper": QUrl.fromLocalFile(str(background)).toString() if background.is_file() else "",
            "wallpaperVideo": is_video_wallpaper(background),
            "wallpaperVideoVolume": self.wallpaper_video_volume(background) if is_video_wallpaper(background) else 0,
            "fallbackWallpaper": QUrl.fromLocalFile(str(fallback_background)).toString()
            if fallback_background.is_file() else "",
            "hideWallpaper": not self.binding_preview and not self.state.get("show_wallpaper", True),
            "wallpaperLayout": self.wallpaper_layout("", background),
            "bottomInset": bottom_inset,
            "characterHidden": bool(self.state.get("character_hidden")),
            "personMode": self.person_mode,
            "bubbleLayout": self.bubble_layout(),
        }
        people = self.placed_people()
        active = self.state.get("character")
        if self.outfit_preview:
            slug, ident = self.outfit_preview
            if slug not in people and active in people:
                people = {slug if key == active else key: value for key, value in people.items()}
            people[slug] = ident
            active = slug
            scene["characterHidden"] = False
        primary = next(iter(people), None)
        stem = self.model_stem(primary, people.get(primary))
        if stem and not scene["characterHidden"]:
            if not self.edit_secondary and self.framing_preview and self.framing_preview[0] == stem:
                scene["framing"] = self.framing_preview[1]
            else:
                scene["framing"] = self.state.get("framing", {}).get(stem, {})
            model = self.character_model_url(stem)
            if model:
                scene["model"] = model
        companions = []
        if not scene["characterHidden"]:
            for slug, selection in people.items():
                if slug == primary:
                    continue
                other_stem = self.model_stem(slug, selection)
                model = self.character_model_url(other_stem) if other_stem else None
                if model:
                    companions.append((slug, other_stem, model))
        scene["companions"] = self.companion_layers(companions, "framing")
        scene["frontCompanion"] = next(
            (slug for slug, _, _ in companions if slug == active), None
        )
        self.wallpaper_diagnostic = {
            "selected": self.state.get("wallpaper"),
            "default": str(fallback_background),
        }
        other = self.second
        if other and other.ready and other.desktop_screen in QApplication.screens():
            screen = other.desktop_screen
            path = Path(self.state.get("second_wallpaper") or fallback_background)
            if not path.is_file():
                path = fallback_background
            secondary = dict(scene,
                wallpaperLayout=self.wallpaper_layout("second_", path),
                wallpaperVideo=is_video_wallpaper(path),
                wallpaperVideoVolume=self.wallpaper_video_volume(path) if is_video_wallpaper(path) else 0,
                hideWallpaper=not self.state.get("second_show_wallpaper", True),
                wallpaper=QUrl.fromLocalFile(str(path)).toString() if path.is_file() else "",
                bottomInset=max(0, screen.geometry().bottom()-screen.availableGeometry().bottom()),
                framing=self.state.get("second_framing", {}).get(stem, {}))
            secondary["companions"] = self.companion_layers(companions, "second_framing")
            if self.edit_secondary and self.framing_preview and self.framing_preview[0] == stem:
                secondary["framing"] = self.framing_preview[1]
            if secondary["hideWallpaper"]:
                secondary["systemBackground"] = windows_background(screen)
            self.present_scene(other, secondary)
        if scene["hideWallpaper"]:
            scene["systemBackground"] = windows_background(self.desktop_screen)
        self.diagnostic_scene = scene
        self.present_scene(self, scene)
        self.last_audio_mouth = None
        self.audio_follow.send()

    def preload_voices(self, slug):
        if slug and slug != "marsha":
            submit(lambda: voice.voice_pack(slug, CHARACTERS, CHARACTERS), lambda _pack, _error: None)

    def preload_interactions(self, slug=None, stem=None):
        stem = stem or self.current_stem()
        if not stem or stem in self.warmed_stems:
            return
        if (CHARACTERS / "l2d" / "spine" / stem / f"{stem}.skel").is_file() or (
                CHARACTERS / "l2d" / "models" / stem / f"{stem}.skel").is_file():
            return
        self.warmed_stems.add(stem)
        slug = slug or self.state.get("character", "marsha")

        def warm():
            if slug == 'voyager':
                uttu.preload_voyager_motions(stem, CHARACTERS, all_body=True)
            else:
                uttu.preload_interaction_motions(stem, CHARACTERS, CHARACTERS)
            if slug in ("marsha", "sentinel"):
                for mood in voice.EXPRESSION_MOTIONS:
                    voice.voice_expression(stem, mood, CHARACTERS, CHARACTERS)
                    voice.facial_expression(stem, mood, CHARACTERS, CHARACTERS)

        def warmed(_result, error):
            if error:
                self.warmed_stems.discard(stem)

        submit(warm, warmed)

    def voyager_pair_for(self, stem, clip_name):
        pairs = self.state.get("voyager_pairs", {})
        local = pairs.get(stem, {}).get(clip_name) or voice.VOYAGER_DEFAULT_PAIRS.get(stem, {}).get(clip_name)
        if local:
            return local
        reference = pairs.get("304803", {}).get(clip_name) or voice.VOYAGER_DEFAULT_PAIRS["304803"].get(clip_name)
        if not reference or stem in {"304803", "304805"}:
            return {}
        motion = reference.get("motion", "")
        if not uttu.VOYAGER_BODY_ACTION.fullmatch(motion):
            return {}
        return reference

    def open_interaction_filters(self):
        from interaction_panel import InteractionPanel
        InteractionPanel.open_for(self)

    def interact_at(self, x, y, target=None):
        if self.person_mode != "show":
            return
        window = self.second if target is not None else self
        view = character_view(window)

        def clicked(raw, companion_slug=None):
            if not raw or (target is not None and (not self.second or self.second.stage is not target)):
                return
            if character_view(window) is not view:
                return
            request = json.loads(raw)
            people = self.placed_people()
            slug = companion_slug or next(iter(people), None)
            stem = self.model_stem(slug, people.get(slug))
            if not request or not stem or not slug:
                return

            filters = self.state.get("interaction_filters", {})
            disabled_actions = filters.get("actions", {}).get(stem, [])
            disabled_voice = filters.get("voice_outfits", {}).get(stem, [])
            self.plugins.clicked()
            action = None
            line = None
            voyager = slug == "voyager" and not request["spine"]
            instrumental = False
            if not voyager and not request["spine"]:
                try:
                    action = uttu.interaction_motion(
                        stem, CHARACTERS, CHARACTERS, self.last_actions.get(stem), disabled=disabled_actions
                    )
                except OSError:
                    pass
            allowed_scores = None
            if voyager:
                pairs = self.state.get("voyager_pairs", {})
                keys = set(pairs.get(stem, {})) | voice.VOYAGER_DEFAULT_PAIRS.get(stem, {}).keys()
                if stem != "304805":
                    keys.update(pairs.get("304803", {}), voice.VOYAGER_DEFAULT_PAIRS["304803"])
                motions = CHARACTERS / "l2d" / "interactions" / stem / "motions"
                allowed_scores = set()
                for name in keys:
                    motion = self.voyager_pair_for(stem, name).get("motion", "")
                    if motion not in disabled_actions and uttu.VOYAGER_BODY_ACTION.fullmatch(motion) and (motions / motion).is_file():
                        allowed_scores.add(name)
            try:
                line = voice.choose_voice(
                    slug, stem, CHARACTERS, CHARACTERS, self.last_voices.get(stem), allow_download=False,
                    language=self.state.get("characters", {}).get(slug, {}).get("voice_language", "en"),
                    allowed_scores=allowed_scores, disabled=disabled_voice,
                )
            except (OSError, ValueError):
                pass
            if voyager:
                instrumental = bool(line and voice.voyager_instrumental(line[1]))
                if not instrumental:
                    try:
                        action = uttu.voyager_dialogue_motion(stem, CHARACTERS, self.last_actions.get(stem),
                                                             disabled=disabled_actions)
                    except OSError:
                        pass
            violin_offset = None
            if voyager and instrumental:
                pair = self.voyager_pair_for(stem, line[0].name)
                filename = pair.get("motion", "")
                if uttu.VOYAGER_BODY_ACTION.fullmatch(filename):
                    candidate = CHARACTERS / "l2d" / "interactions" / stem / "motions" / filename
                    if candidate.is_file():
                        action = candidate
                        violin_offset = pair.get("offset", 0)
            if action:
                self.last_actions[stem] = action.name
            sound = None
            if line:
                path, transcript, _ = line
                transcript, english = voice.caption_pair(slug, path, transcript, CHARACTERS)
                self.last_voices[stem] = path.name
                sound = {
                    "url": QUrl.fromLocalFile(str(path)).toString(),
                    "text": transcript,
                    "english": english,
                    "mood": None if instrumental else voice.voice_mood(slug, transcript, CHARACTERS),
                    "instrumental": instrumental,
                    "violinOffset": violin_offset,
                }
                disabled_expressions = filters.get("expressions", {}).get(stem, [])
                if sound["mood"] and disabled_expressions and voice.facial_expression_disabled(
                    stem, sound["mood"], disabled_expressions, expression_options(stem, str(CHARACTERS))
                ):
                    sound["mood"] = None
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
            payload = json.dumps([request["token"], motion_url, sound, disabled_actions])
            if companion_slug:
                view.page().runJavaScript(f"window.playCompanionAction?.({json.dumps(slug)}, {payload})")
            else:
                view.page().runJavaScript(f"window.playCharacterAction?.(...{payload})")

        def primary_clicked(raw):
            if raw and raw != "null":
                clicked(raw)
                return
            if len(self.placed_people()) < 2 or character_view(window) is not view:
                return

            def queued(identifier):
                if not identifier:
                    return

                def poll(attempt=0):
                    if character_view(window) is not view:
                        return

                    def result(value):
                        if value:
                            hit = json.loads(value)
                            if hit and hit["slug"] in self.placed_people():
                                clicked(json.dumps(hit["request"]), hit["slug"])
                        elif attempt < 8:
                            QTimer.singleShot(20, self, lambda: poll(attempt + 1))

                    view.page().runJavaScript(f"window.takeCompanionClick?.({int(identifier)})", result)

                poll()

            view.page().runJavaScript(f"window.queueCompanionClick?.({x}, {y})", queued)

        script = f"JSON.stringify(window.clickCharacter?.({x}, {y}) ?? null)"
        view.page().runJavaScript(script, primary_clicked)

    @staticmethod
    def model_stem(character, selected):
        stem = MODELS[selected][1] if character == "marsha" and selected in MODELS else selected
        return stem if character and isinstance(stem, str) and stem.isdigit() else None

    def current_stem(self):
        return self.model_stem(self.state.get("character", "marsha"), self.state.get("model"))

    def companion_layers(self, companions, framing_key):
        framing = self.state.get(framing_key, {})
        preview = self.framing_preview if self.edit_secondary == (framing_key == "second_framing") else None
        return [{"slug": slug, "model": model,
                 "framing": preview[1] if preview and preview[0] == stem else framing.get(stem, {})}
                for slug, stem, model in companions]

    @staticmethod
    def character_model_url(stem):
        for kind in ("cubism", "spine", "models"):
            folder = CHARACTERS / "l2d" / kind / stem
            for suffix in (".model3.json", ".skel"):
                path = folder / (stem + suffix)
                if path.is_file():
                    if suffix == ".model3.json":
                        try:
                            uttu.repair_cached_model_texture_order(stem, path)
                        except (OSError, ValueError, KeyError, TypeError) as error:
                            diagnostics.failed("造型贴图顺序修复失败", error)
                    return QUrl.fromLocalFile(str(path)).toString()
        return None

    @staticmethod
    def bubble_defaults(mode):
        return {"y": 0, "scale": 100} if mode == "bottom" else {"x": 0, "y": 0, "scale": 100}

    def bubble_layout(self):
        mode = self.state.get("bubble_position", "right")
        if mode not in ("off", "right", "lower", "bottom"):
            mode = "right"
        layouts = self.state.get("bubble_layouts", {})
        saved = layouts.get(mode, {}) if isinstance(layouts, dict) else {}
        defaults = self.bubble_defaults(mode)
        return {"mode": mode, **{key: saved.get(key, default) if isinstance(saved, dict) else default
                                 for key, default in defaults.items()}}

    def adjust_bubble_layout(self, mode):
        if mode not in ("right", "lower", "bottom"):
            return
        dialog = PanelDialog(self, "调整字幕位置与大小" if mode == "bottom" else "调整对话框位置")
        form = QFormLayout()
        dialog.body.addLayout(form)
        saved = self.bubble_layout()
        controls = {}
        for key, label, low, high in (("x", "左右（负值向左）", -100, 100),
                                      ("y", "上下（负值向上）", -100, 100),
                                      ("scale", "缩放", 60, 160)):
            spin = DragSpinBox()
            spin.setRange(low, high)
            spin.setSuffix("%")
            spin.setValue(saved.get(key, 0))
            form.addRow(label, spin)
            if mode == "bottom" and key == "x":
                spin.setRange(0, 0)
                spin.setReadOnly(True)
                spin.setEnabled(False)
                spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
                spin.setStyleSheet("QSpinBox:disabled, QLineEdit:disabled { color: #817b75; background: #242321; border-color: #443f39; }")
                caption = form.labelForField(spin)
                caption.setEnabled(False)
                caption.setStyleSheet("color: #817b75;")
            controls[key] = spin

        def values():
            return {key: spin.value() for key, spin in controls.items() if spin.isEnabled()}

        def preview(*_args, active=True):
            layout = dict(values(), mode=mode) if active else self.bubble_layout()
            for window in (self, self.second):
                if not window:
                    continue
                args = json.dumps([layout, active, self.state.get("character", "marsha")])
                character_view(window).page().runJavaScript(f"window.previewBubbleLayout?.(...{args})")

        for spin in controls.values():
            spin.valueChanged.connect(preview)
        reset = QPushButton("恢复默认")

        def restore():
            defaults = self.bubble_defaults(mode)
            for key, spin in controls.items():
                spin.blockSignals(True)
                spin.setValue(defaults.get(key, 0))
                spin.blockSignals(False)
            preview()

        reset.clicked.connect(restore)
        actions, _ = dialog.save_cancel_row(reset=reset)
        form.addRow(actions)
        dialog.setMinimumWidth(340)
        preview()
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.state.setdefault("bubble_layouts", {})[mode] = values()
                self.save_scene()
        finally:
            preview(active=False)
            dialog.deleteLater()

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

        drafts = [dict(saved), dict(self.state.get("second_framing", {}).get(stem, {}))]
        self.edit_secondary = False
        if len(QApplication.screens()) > 1:
            picker = PanelCombo()
            picker.addItems(["主屏", "副屏"])
            form.insertRow(0, "调整屏幕", picker)
            def switch(index):
                drafts[int(self.edit_secondary)] = values()
                self.edit_secondary = bool(index)
                for key, spin in controls.items():
                    spin.blockSignals(True)
                    spin.setValue(drafts[index].get(key, defaults[key]))
                    spin.blockSignals(False)
                preview()
            picker.currentIndexChanged.connect(switch)

        def preview():
            self.framing_preview = (stem, values())
            self.update_stage()

        for control in controls.values():
            control.valueChanged.connect(preview)
        reset = QPushButton("恢复默认")

        def restore():
            for key, control in controls.items():
                control.setValue(defaults[key])

        reset.clicked.connect(restore)
        actions, _ = dialog.save_cancel_row(reset=reset)
        form.addRow(actions)
        dialog.adjustSize()
        area = self.menu.screen().availableGeometry()
        anchor = self.drawer.mapToGlobal(QPoint(self.drawer.width(), self.drawer.height()))
        x = max(area.left(), min(anchor.x() - dialog.width(), area.right() + 1 - dialog.width()))
        y = max(area.top(), min(anchor.y() + 12, area.bottom() + 1 - dialog.height()))
        dialog.move(x, y)
        result = dialog.exec()
        self.framing_preview = None
        drafts[int(self.edit_secondary)] = values()
        self.edit_secondary = False
        if result == QDialog.DialogCode.Accepted:
            for key, draft in zip(("framing", "second_framing"), drafts):
                saved_framing = self.state.setdefault(key, {})
                if not draft or draft == defaults:
                    saved_framing.pop(stem, None)
                else:
                    saved_framing[stem] = draft
            self.save_scene()
        else:
            self.update_stage()
        dialog.deleteLater()

    def apply_wallpaper(self, path, secondary=False):
        self.set_wallpaper_path(path, secondary)
        self.save_scene()

    def set_wallpaper_path(self, path, secondary=False):
        prefix = "second_" if secondary else ""
        self.wallpaper_layout(prefix, path)
        diagnostics.event("切换壁纸", "副屏" if secondary else "主屏")
        self.state[prefix+"wallpaper"] = str(path)
        self.state[prefix+"show_wallpaper"] = True

    @Slot(bool, float)
    def send_audio_level(self, active, level):
        if self.person_mode != "show":
            self.last_audio_mouth = None
            return
        people = self.placed_people()
        primary = next(iter(people), None)
        stem = self.model_stem(primary, people.get(primary))
        choice = self.audio_follow.config["mouths"].get(stem, "")
        mouth = mouth_options(stem, str(CHARACTERS)).get(choice, ("", {}))[1]
        face_choice = self.audio_follow.config["expressions"].get(stem, "")
        face = expression_options(stem, str(CHARACTERS)).get(face_choice, ("", []))[1]
        signature = (stem, choice, face_choice)
        changed = getattr(self, "last_audio_mouth", None) != signature
        self.last_audio_mouth = signature
        payload = json.dumps([active, level, mouth if changed else None, face if changed else None])
        character_view(self).page().runJavaScript(f"window.updateDesktopAudio?.(...{payload})")
        if self.second and self.second.ready:
            character_view(self.second).page().runJavaScript(f"window.updateDesktopAudio?.(...{payload})")

    def save_audio_settings(self):
        self.state["desktop_audio"] = dict(self.audio_follow.config)
        self.save_scene()

    def desktop_diagnostics(self):
        user = C.WinDLL("user32")
        user.GetParent.argtypes = (W.HWND,)
        user.GetParent.restype = W.HWND
        user.FindWindowW.argtypes = (W.LPCWSTR, W.LPCWSTR)
        user.FindWindowW.restype = W.HWND
        user.IsWindowVisible.argtypes = (W.HWND,)
        user.IsWindowVisible.restype = W.BOOL
        parent = user.GetParent(int(self.winId())) if self.attached else None
        native = []
        if self.attached:
            host = desktop_host(create=False)
            for title, window in (("主屏", self), ("副屏", self.second)):
                if window is None:
                    continue
                hwnd = int(window.winId())
                matches = bool(host and user.GetParent(hwnd) == host)
                visible = bool(user.IsWindowVisible(hwnd))
                level = "正常" if matches and visible else "警告"
                native.append(f"{title} Windows 挂载 {level} | 当前宿主匹配 {matches} | 窗口可见标记 {visible}")
        user.GetWindowLongW.argtypes = (W.HWND, C.c_int)
        user.GetWindowLongW.restype = W.LONG
        menu_top = bool(user.GetWindowLongW(int(self.menu.winId()), -20) & 8)
        native.append("菜单 Windows 层级：" + ("警告，菜单处于最上层" if menu_top else "普通层"))

        taskbar = user.FindWindowW("Shell_TrayWnd", None)
        if taskbar:
            taskbar_state = "Windows 标记为可见" if user.IsWindowVisible(taskbar) else "Windows 标记为隐藏"
        else:
            taskbar_state = "未找到 Windows 任务栏窗口"
        inset = getattr(self, "diagnostic_scene", {}).get("bottomInset", 0)
        area = self.stage.size()
        return [
            *native,
            f"桌面挂载：{'已连接宿主窗口' if parent else '宿主窗口已断开' if self.attached else '普通窗口模式'}",
            f"自动识别显示器：{len(QApplication.screens())} 块",
            "主屏背景：" + ("应用壁纸" if self.state.get("show_wallpaper", True) else "应用壁纸已隐藏"),
            "副屏：" + ((self.second.problem or "页面已加载") if self.second else "未启用或未连接"),
            "副屏背景：" + (Path(self.state.get("second_wallpaper") or "").name or "默认" if self.state.get("second_show_wallpaper", True) else "应用壁纸已隐藏"),
            f"Windows 任务栏：{taskbar_state} | 底部预留 {inset} px",
            f"渲染控件：{area.width()} × {area.height()} | 菜单窗口："
            f"{'已显示' if self.menu.isVisible() else '已隐藏'}",
        ]

    @property
    def character_stage(self):
        return character_view(self)

    def record_stage_load(self, ready):
        self.stage_problem = "" if ready else "桌面渲染页面加载失败"

    def record_stage_exit(self, status, code):
        self.stage_problem = f"渲染进程已终止（{status.name}，退出码 {code}）"

    def open_audio_settings(self):
        dialog = AudioSettings(self, self.audio_follow)
        try:
            dialog.exec()
        finally:
            self.person_rule_preview = None
            self.check_person_mode()
        dialog.refresh_timer.stop()
        dialog.screen_timer.stop()
        if not self.audio_follow.config["enabled"]:
            self.audio_follow.close()
        dialog.deleteLater()

    def choose_wallpaper(self):
        ResourceLibrary(self).exec()

    def choose_character(self):
        ResourceLibrary(self, people=True).browse_people()

    def placed_people(self):
        state = self.state
        current = state.get("character", "marsha")
        old = state.get("companion_character")
        order = list(state.get("placed_people", {}))
        models = dict(state.get("placed_people", {}))
        if old:
            models[old] = state.get("companion_model")
            if state.get("editing_added_character", state.get("primary_on_right", False)):
                order.extend((old, current))
        order.extend((current, old))
        models[current] = state.get("model")
        return {slug: models[slug] for slug in order if slug}

    def enforce_placement_limit(self):
        people = self.placed_people()
        if len(people) <= self.max_placed_people:
            return
        kept = dict(list(people.items())[:self.max_placed_people])
        if self.state.get("character", "marsha") not in kept:
            slug = next(iter(kept))
            self.state.update(character=slug, model=kept[slug])
        self.save_placed_people(kept)

    def save_placed_people(self, people):
        self.state["placed_people"] = people
        for key in ("companion_character", "companion_model", "primary_on_right",
                    "editing_added_character", "added_character_offset"):
            self.state.pop(key, None)

    def use_companion(self, slug):
        people = self.placed_people()
        record = self.state.get("characters", {}).get(slug, {})
        model = record.get("default")
        if not model or slug in people or len(people) >= self.max_placed_people:
            return
        people[slug] = model
        self.save_placed_people(people)
        self.state["character_hidden"] = False
        self.save_scene()
        self.preload_voices(slug)
        self.preload_interactions(slug, self.model_stem(slug, model))
        if self.drawer.isVisible():
            self.populate_drawer()
            self.position_menu()

    def remove_placed_person(self, slug):
        people = self.placed_people()
        if slug not in people or len(people) <= 1:
            return
        del people[slug]
        self.save_placed_people(people)
        if slug == self.state.get("character"):
            self.variant_request = None
            next_slug = next(iter(people))
            self.state.update(character=next_slug, model=people[next_slug])
            self.preload_interactions()
        self.save_scene()
        if self.drawer.isVisible():
            self.populate_drawer()
            self.position_menu()

    def switch_edit_character(self, slug):
        people = self.placed_people()
        current = self.state.get("character", "marsha")
        if slug not in people or slug == current:
            return
        self.variant_request = None
        self.save_placed_people(people)
        self.state.update(character=slug, model=people[slug])
        front = None if slug == next(iter(people)) else slug
        script = f"window.setFrontCompanion?.({json.dumps(front)})"
        for window in (self, self.second):
            if window is None:
                continue
            window.stage.page().runJavaScript(script)
            overlay = getattr(window, "character_overlay", None)
            if overlay and overlay.ready:
                overlay.view.page().runJavaScript(script)
        self.preload_interactions()
        if self.drawer.isVisible():
            self.populate_drawer(reset_scroll=True)
            self.position_menu()

    def eventFilter(self, watched, event):
        if watched in getattr(self, "drawer_character_widgets", ()) and event.type() == QEvent.Type.Wheel:
            delta = event.angleDelta().y() or event.angleDelta().x()
            people = list(self.placed_people())
            current = self.state.get("character", "marsha")
            if delta and current in people and len(people) > 1:
                index = (people.index(current) + (-1 if delta > 0 else 1)) % len(people)
                self.switch_edit_character(people[index])
            return True
        return super().eventFilter(watched, event)

    def character_outfits(self, character):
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
        return variants

    def apply_bound_wallpaper(self):
        stem = self.current_stem()
        path = self.state.get("outfit_wallpapers", {}).get(stem)
        if path and Path(path).is_file():
            self.set_wallpaper_path(Path(path))

    def rotation_mode(self):
        config = self.state.get("character_rotation", {})
        return config.get("mode") if config.get("enabled") and config.get("people") else None

    def configure_rotation(self):
        self.rotation_timer.stop()
        config = self.state.get("character_rotation", {})
        if self.rotation_mode() == "timer":
            minutes = config.get("minutes", 10)
            if type(minutes) is not int or not 1 <= minutes <= MAX_ROTATION_MINUTES:
                minutes = 10
            self.rotation_timer.start(minutes * 60_000)

    def start_rotation(self):
        config = self.state.get("character_rotation", {})
        if self.rotation_mode() not in ("boot", "resume"):
            return
        # On Windows the monotonic clock measures time since system boot.
        boot = time.time() - time.monotonic()
        prepared = config.pop("boot_prepared", False)
        if not prepared and abs(boot - config.get("last_boot", 0)) <= 60:
            return
        config["last_boot"] = boot
        # If the app was closed at shutdown, select before the first stage load.
        if not prepared:
            self.select_boot_outfit()
        self.write_scene()

    def prepare_shutdown_rotation(self):
        if self.rotation_mode() not in ("boot", "resume"):
            return
        config = self.state["character_rotation"]
        if config.get("boot_prepared"):
            return
        self.select_boot_outfit()
        config["boot_prepared"] = True
        self.write_scene()

    def select_boot_outfit(self):
        # No WebEngine or model loading during session teardown or early startup.
        choice = self.next_rotation()
        if not choice:
            return
        slug, ident = choice
        current = self.state.get("character", "marsha")
        people = self.placed_people()
        if slug != current and slug not in people:
            people = {slug if key == current else key: model for key, model in people.items()}
        people[slug] = ident
        self.save_placed_people(people)
        self.state.update(character=slug, model=ident)
        self.apply_bound_wallpaper()

    def rotate_outfit(self):
        config = self.state.get("character_rotation", {})
        if self.rotation_mode() not in ("timer", "fullscreen", "resume"):
            return
        if config.get("mode") == "fullscreen" and not self.in_fullscreen:
            return
        if config["mode"] != "resume" and (QApplication.activeModalWidget() or self.variant_request):
            if not self.rotation_pending:
                self.rotation_pending = True
                QTimer.singleShot(1000, self, self.retry_rotation)
            return
        choice = self.next_rotation()
        if choice:
            slug, ident = choice
            self.use_character(slug, show=not self.state.get("character_hidden"), outfit=ident)
            diagnostics.event("人物自动轮换", f"{slug} / {self.current_stem()}")

    def next_rotation(self):
        if time.monotonic() - self.last_rotation < 10:
            return
        config = self.state["character_rotation"]
        current = (self.state.get("character", "marsha"), self.current_stem())
        choices = []
        installed = self.state.get("characters", {})
        exclusions = config.get("excluded_outfits", {})
        for slug in config["people"]:
            if slug not in installed:
                continue
            excluded = exclusions.get(slug, ())
            for _, ident, stem in self.character_outfits(slug):
                if stem in excluded:
                    continue
                if character_assets.variant_present(stem, CHARACTERS):
                    choices.append((slug, ident, stem))
        # With six or fewer outfits, excluding the last five forces a fixed cycle.
        # Remember the whole round instead, and start a fresh draw when it ends.
        limit = 6 if len(choices) <= 6 else 5
        choices = [item for item in choices if (item[0], item[2]) != current]
        if not choices:
            return
        history = self.state.get("rotation_history", [])
        history = history[-limit:] if isinstance(history, list) else []
        available = [item for item in choices if item[2] not in history]
        if not available:
            history = []
            available = choices
        slug, ident, stem = random.choice(available)
        self.state["rotation_history"] = (history + [stem])[-limit:]
        self.last_rotation = time.monotonic()
        return slug, ident

    def retry_rotation(self):
        self.rotation_pending = False
        if self.rotation_mode() in ("timer", "fullscreen"):
            self.rotate_outfit()

    def use_character(self, slug, *, show=True, outfit=None):
        current = self.state.get("character", "marsha")
        people = self.placed_people()
        if slug and slug != current and slug in people:
            self.state["character_hidden"] = not show
            self.switch_edit_character(slug)
            if outfit is not None:
                self.select_model(outfit)
            else:
                self.apply_bound_wallpaper()
                self.save_scene()
            return

        if current != slug:
            self.save_placed_people({slug if key == current else key: model
                                     for key, model in people.items()
                                     if key != current or slug})
        self.state["character_hidden"] = not show
        self.state["character"] = slug
        if slug == "marsha":
            selected = self.state.get("characters", {}).get(slug, {}).get("default", "默认")
        elif slug:
            selected = self.state["characters"][slug]["default"]
        else:
            selected = None
        self.select_model(selected if outfit is None else outfit)
        self.preload_voices(slug)

    def select_model(self, name):
        self.variant_request = None
        self.state["model"] = name
        self.apply_bound_wallpaper()
        self.save_scene()
        self.preload_interactions()
        if self.drawer.isVisible():
            self.populate_drawer()
            self.position_menu()

    def populate_drawer(self, *, reset_scroll=False):
        self.variant_rows = {}
        scrollbar = self.drawer_scroll.verticalScrollBar()
        previous_scroll = 0 if reset_scroll else scrollbar.value()
        while self.drawer_layout.count():
            widget = self.drawer_layout.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.drawer_status.hide()
        selected = self.state.get("model")
        character = self.state.get("character", "marsha")
        tab_order = self.placed_people()
        self.drawer_character_widgets = {self.drawer_character_bar}
        while self.drawer_character_row.count():
            widget = self.drawer_character_row.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.drawer_character_bar.setVisible(len(tab_order) > 1)
        if len(tab_order) > 1:
            from audio_settings import settings_tab
            for slug in tab_order:
                record = self.state.get("characters", {}).get(slug, {})
                label = record.get("title") or ("玛尔莎" if slug == "marsha" else slug)
                tab = settings_tab(label)
                tab.setStyleSheet(tab.styleSheet().replace("font-size:15px; font-weight:500",
                                                           "font-size:14px; font-weight:400"))
                tab.setMinimumWidth(0)
                tab.setToolTip(label)
                tab.setAccessibleName(label)
                tab.setStyleSheet(tab.styleSheet().replace("7px 16px", "7px 4px"))
                width = (DRAWER_WIDTH - 18) // len(tab_order) - 10
                tab.setText(tab.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, width))
                tab.setChecked(slug == character)
                def select_person(_checked=False, target=slug, button=tab):
                    button.setChecked(True)
                    self.switch_edit_character(target)

                tab.clicked.connect(select_person)
                self.drawer_character_widgets.add(tab)
                tab.installEventFilter(self)
                self.drawer_character_row.addWidget(tab, 1)
        self.drawer_scroll.setVisible(bool(selected and character))
        self.drawer_adjust.setVisible(bool(selected and character))
        if not selected or not character:
            self.drawer_status.setText("请先选择人物")
            self.drawer_status.show()
            self.drawer.setFixedHeight(self.drawer_status.sizeHint().height())
            return
        variants = self.character_outfits(character)
        max_rows = min(6, max(1, (self.desktop_screen.availableGeometry().height() - 195)
                               // VARIANT_HEIGHT))
        visible_rows = min(max_rows, max(1, len(variants)))
        self.drawer_scroll.setFixedHeight(visible_rows * VARIANT_HEIGHT)
        for name, ident, stem in variants:
            button = self.outfit_button(name, stem)
            self.variant_rows[stem] = button
            button.setCheckable(True)
            button.setChecked(ident == selected)
            button.clicked.connect(
                lambda checked=False, value=ident, control=button:
                self.apply_variant(character, value, control)
            )
            self.drawer_layout.addWidget(button)
        self.drawer_layout.activate()
        tab_height = self.drawer_character_bar.height() if len(tab_order) > 1 else 0
        self.drawer.setFixedHeight(tab_height + self.drawer_scroll.height() + self.drawer_adjust.height())
        scrollbar.setValue(previous_scroll)

    def outfit_button(self, name, stem):
        button = QPushButton(name)
        button.setObjectName("variantRow")
        button.setFixedHeight(VARIANT_HEIGHT)
        button.setIconSize(QSize(28, 28))
        self.load_variant_icon(stem, button)
        return button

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
            from shiboken6 import isValid
            if not error and isValid(button):
                button.setIcon(variant_icon(path))

        url = f"{uttu.ART}/headicon_small/{stem}.webp"
        submit(lambda: uttu.download(url, cached), ready)

    def apply_variant(self, character, ident, button):
        if (character == "marsha" and ident in MODELS) or character_assets.variant_present(ident, CHARACTERS):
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


class DialogButtonTranslator(QTranslator):
    labels = {"Yes": "确定", "No": "取消", "OK": "确定", "Cancel": "取消",
              "Save": "保存", "Close": "关闭", "Retry": "重试", "Open": "打开"}

    def translate(self, context, source, disambiguation=None, n=-1):
        if context in ("QPlatformTheme", "QDialogButtonBox", "QMessageBox"):
            return self.labels.get(source.replace("&", ""))
        return None


if __name__ == "__main__":
    set_app_user_model_id()
    if "--native-gpu" in sys.argv:
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
        software_flags = {"--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--use-angle=swiftshader"}
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(flag for flag in flags if flag not in software_flags)
    app = QApplication(sys.argv)
    dialog_buttons = DialogButtonTranslator(app)
    app.installTranslator(dialog_buttons)
    app.setApplicationName("1999Desk")
    app.setApplicationVersion(diagnostics.VERSION)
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


