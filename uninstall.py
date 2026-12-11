"""Uninstall helper with a visible progress window.

Shows one dialog for the choices, then a small progress window while it closes
running copies, clears the startup entry and optionally removes user data.
"""
from pathlib import Path
import os
import sys

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QLabel, QMessageBox, QProgressBar,
    QPushButton, QVBoxLayout, QHBoxLayout,
)

STYLE = """
QDialog { background: #1c1b1a; }
QLabel { color: #e9ded0; font: 14px 'Microsoft YaHei'; }
QLabel#title { font: 16px 'Microsoft YaHei'; color: #df6931; }
QLabel#path { color: #a89a8c; font: 12px 'Microsoft YaHei'; }
QCheckBox { color: #e9ded0; font: 13px 'Microsoft YaHei'; }
QProgressBar {
    border: 1px solid #615147; border-radius: 4px; background: #282624;
    height: 8px; text-align: center; color: transparent;
}
QProgressBar::chunk { background: #df6931; border-radius: 3px; }
QPushButton {
    background: #282624; color: #e9ded0; border: 1px solid #615147;
    border-radius: 5px; padding: 7px 18px; font: 13px 'Microsoft YaHei';
}
QPushButton:hover { border-color: #df6931; background: #3b2921; }
QPushButton#primary { background: #df6931; color: #1c1b1a; border: none; font-weight: bold; }
QPushButton#primary:hover { background: #e87a45; }
"""


class Worker(QThread):
    progress = Signal(int, str)
    done = Signal(bool, str)

    def __init__(self, project, script_path, launch_path, run_key, run_name, data_path,
                 delete_data, delete_program):
        super().__init__()
        self.project = project
        self.script_path = script_path
        self.launch_path = launch_path
        self.run_key = run_key
        self.run_name = run_name
        self.data_path = data_path
        self.delete_data = delete_data
        self.delete_program = delete_program

    def run(self):
        try:
            self.progress.emit(10, "正在关闭运行中的 1999Desk…")
            self.stop_copies()

            self.progress.emit(35, "正在清除开机启动项…")
            self.clear_startup()

            if self.delete_data:
                self.progress.emit(50, "正在删除用户设置和缓存…")
                self.remove_data()

            if self.delete_program:
                self.progress.emit(75, "正在删除程序文件…")
                self.remove_program()

            self.progress.emit(100, "完成")
            self.done.emit(True, "")
        except Exception as error:  # noqa: BLE001 - report any failure to the UI
            self.done.emit(False, str(error))

    def remove_program(self):
        """Queue deletion of the install folder from outside the folder.

        The running interpreter lives inside the folder we want to remove, so we
        hand the job to a detached helper that waits for us to exit first.
        """
        import subprocess
        program = Path(self.project)
        if not program.is_dir():
            return
        # Refuse to delete anything that does not look like our install.
        if not (program / "desk.py").is_file():
            raise OSError("安装目录结构异常，已跳过删除程序文件。")
        if program.is_symlink() or program.parent == program:
            raise OSError("安装目录是链接或根目录，已跳过删除。")

        script = (
            "$target = '" + str(program).replace("'", "''") + "'; "
            "Start-Sleep -Seconds 3; "
            "Remove-Item -LiteralPath $target -Recurse -Force -ErrorAction SilentlyContinue"
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
            close_fds=True,
        )

    def stop_copies(self):
        import subprocess
        pattern = self.script_path.lower()
        try:
            output = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" "
                 "| Select-Object ProcessId,CommandLine | ConvertTo-Csv -NoTypeInformation"],
                capture_output=True, text=True, timeout=25,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return
        import csv, io
        for row in csv.DictReader(io.StringIO(output)):
            command = (row.get("CommandLine") or "").lower()
            if pattern not in command:
                continue
            try:
                pid = int(row["ProcessId"])
            except (KeyError, TypeError, ValueError):
                continue
            _terminate(pid)

    def clear_startup(self):
        import winreg
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                                 0, winreg.KEY_ALL_ACCESS)
        except OSError:
            return
        try:
            try:
                value, _ = winreg.QueryValueEx(key, self.run_name)
            except OSError:
                return
            if self.launch_path.lower() in str(value).lower():
                winreg.DeleteValue(key, self.run_name)
        finally:
            winreg.CloseKey(key)

    def remove_data(self):
        data = Path(self.data_path)
        if not data.is_dir():
            return
        if data.is_symlink():
            raise OSError("用户数据目录是链接，已跳过删除。")
        import shutil
        for root, dirs, _files in os.walk(data):
            if Path(root).is_symlink():
                continue
        shutil.rmtree(data)


def _terminate(pid):
    import ctypes
    PROCESS_TERMINATE = 0x0001
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if handle:
        ctypes.windll.kernel32.TerminateProcess(handle, 0)
        ctypes.windll.kernel32.CloseHandle(handle)


class Confirm(QDialog):
    def __init__(self, project, has_data):
        super().__init__()
        self.setWindowTitle("1999DeskPaper uninstall")
        self.setStyleSheet(STYLE)
        self.setFixedWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        title = QLabel("卸载 1999Desk")
        title.setObjectName("title")
        layout.addWidget(title)

        body = QLabel("将关闭正在运行的 1999Desk，并清除本副本的开机启动项。")
        body.setWordWrap(True)
        layout.addWidget(body)

        path = QLabel(str(project))
        path.setObjectName("path")
        path.setWordWrap(True)
        layout.addWidget(path)

        self.program_box = QCheckBox("删除程序文件（整个安装目录）")
        self.program_box.setChecked(True)
        layout.addWidget(self.program_box)

        self.data_box = None
        if has_data:
            self.data_box = QCheckBox("同时删除用户设置和缓存（所有 1999Desk 副本共用）")
            self.data_box.setChecked(False)
            layout.addWidget(self.data_box)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        go = QPushButton("卸载")
        go.setObjectName("primary")
        go.clicked.connect(self.accept)
        go.setDefault(True)
        row.addWidget(cancel)
        row.addWidget(go)
        layout.addLayout(row)

    def delete_data(self):
        return bool(self.data_box and self.data_box.isChecked())

    def delete_program(self):
        return self.program_box.isChecked()


class Progress(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("1999DeskPaper uninstall")
        self.setStyleSheet(STYLE)
        self.setFixedWidth(430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        self.label = QLabel("准备中…")
        self.label.setWordWrap(True)
        layout.addWidget(self.label)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        layout.addWidget(self.bar)

        layout.addSpacing(4)
        self.ok = QPushButton("完成")
        self.ok.setObjectName("primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.ok)
        layout.addLayout(row)

    def set_step(self, value, text):
        self.bar.setValue(value)
        self.label.setText(text)


def _set_taskbar_identity(app_id="1999Desk.Paper"):
    """Show our own taskbar icon instead of the Python interpreter's."""
    import ctypes
    from ctypes import wintypes
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = (wintypes.LPCWSTR,)
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        pass


def main():
    project = Path(__file__).resolve().parent
    script_path = str(project / "desk.py")
    launch_path = str(project / "launch.bat")
    run_name = "1999DeskPaper"
    data_path = Path(os.environ.get("LOCALAPPDATA", "")) / "1999Desk"

    if not Path(script_path).is_file():
        app = QApplication(sys.argv)
        QMessageBox.critical(None, "1999Desk uninstall",
                             "找不到 1999Desk 的安装位置，无法继续。")
        return 1

    _set_taskbar_identity()
    app = QApplication(sys.argv)
    app.setApplicationName("1999Desk uninstall")
    icon_path = project / "assets" / "1999desk.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    confirm = Confirm(project, data_path.is_dir())
    if confirm.exec() != QDialog.DialogCode.Accepted:
        return 0

    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    progress = Progress()
    worker = Worker(project, script_path, launch_path, run_key, run_name,
                    str(data_path), confirm.delete_data(), confirm.delete_program())
    worker.progress.connect(progress.set_step)

    state = {"ok": None, "error": ""}

    def finished(ok, error):
        state["ok"] = ok
        state["error"] = error
        if ok:
            progress.set_step(100, "卸载完成。可以关闭此窗口。")
            progress.ok.setEnabled(True)
        else:
            progress.label.setText("卸载失败：" + error)
            progress.bar.setStyleSheet("QProgressBar::chunk { background: #c0392b; }")
            progress.ok.setEnabled(True)

    worker.done.connect(finished)
    progress.show()
    QTimer.singleShot(80, worker.start)
    progress.exec()
    worker.wait(3000)

    if state["ok"]:
        if confirm.delete_program():
            note = "程序文件已安排删除，关闭此窗口后几秒内会自动清理干净。"
        else:
            note = "程序文件已保留。如需完全移除，请手动删除：\n" + str(project)
        QMessageBox.information(None, "1999Desk uninstall",
                                "已从开机启动项中移除。\n\n" + note)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
