"""Settings and lifetime for desktop audio that controls the avatar's mouth."""
from time import monotonic
from datetime import datetime
import platform
import os
import PySide6
import voice
import json
from pathlib import Path
import desk_diagnostics as diagnostics
from functools import lru_cache


@lru_cache(maxsize=128)
def mouth_options(stem, cache=""):
    assets = Path(__file__).parent / "assets" / "characters"
    paths = list((assets / "l2d" / "expressions" / str(stem)).glob("t_*.motion3.json"))
    if cache:
        paths.extend((Path(cache) / "l2d" / "interactions" / str(stem) / "motions").glob("t_*.motion3.json"))
    paths.extend((assets / "l2d" / "talk" / str(stem)).glob("t_*.motion3.json"))
    options = {}
    for path in sorted(paths):
        if "bizui" in path.name.lower():
            continue
        try:
            motion = json.loads(path.read_text(encoding="utf-8"))
            duration = motion["Meta"]["Duration"]
            curves = [curve for curve in motion["Curves"] if curve["Target"] == "Parameter"]
        except (OSError, ValueError, KeyError):
            continue
        key = path.name.removesuffix(".motion3.json")
        options[key] = (key.removeprefix("t_"), {"key": str(stem) + ":" + key, "duration": duration, "curves": curves})
    return options


@lru_cache(maxsize=128)
def expression_options(stem, cache=""):
    assets = Path(__file__).parent / "assets" / "characters"
    paths = list((assets / "l2d" / "facial-expressions" / str(stem)).glob("*.exp3.json"))
    if cache:
        paths.extend((Path(cache) / "l2d" / "interactions" / str(stem) / "expressions").glob("*.exp3.json"))
    entries = []
    catalog = assets / "l2d" / "facial-expressions" / str(stem) / "catalog.json"
    cached_catalog = Path(cache) / "l2d" / "interactions" / str(stem) / "catalog.json" if cache else Path()
    try:
        if catalog.is_file():
            entries = json.loads(catalog.read_text(encoding="utf-8"))
        elif cache and cached_catalog.is_file():
            entries = json.loads(cached_catalog.read_text(encoding="utf-8"))["FileReferences"].get("Expressions", [])
    except (OSError, ValueError, KeyError):
        pass
    files = {path.name: path for path in paths}
    if entries:
        choices = [(entry["Name"], files.get(Path(entry["File"]).name)) for entry in entries]
    else:
        choices = [(path.name.removesuffix(".exp3.json"), path) for path in sorted(paths)]
    options = {}
    for key, path in sorted(choices):
        if path is None:
            continue
        try:
            parameters = json.loads(path.read_text(encoding="utf-8"))["Parameters"]
            face = [p for p in parameters if "mouth" not in p["Id"].lower()]
        except (OSError, ValueError, KeyError):
            continue
        options[key] = (key.removeprefix("e_"), face)
    return options


from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtCore import QRectF, QFileInfo, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QApplication, QCheckBox, QComboBox, QFileIconProvider, QFormLayout, QHBoxLayout,
    QLabel, QListView, QPlainTextEdit, QProgressBar, QPushButton, QSlider, QMessageBox,
)

from desktop_audio import CoreAudio
from library import PanelDialog, PanelCombo, is_video_wallpaper


class AudioFollow(QObject):
    changed = Signal()
    level_changed = Signal(bool, float)

    def __init__(self, parent, saved):
        super().__init__(parent)
        self.config = {
            "enabled": bool(saved.get("enabled")),
            "mouths": dict(saved.get("mouths") or {}),
            "expressions": dict(saved.get("expressions") or {}),
            "device": str(saved.get("device") or ""),
            "program": str(saved.get("program") or ""),
            "label": str(saved.get("label") or ""),
        }
        self.core = None
        self.programs = {}
        self.level = 0.0
        self.active = False
        self.error = ""
        self.refresh_at = 0
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.tick)

    def start(self):
        if self.config["enabled"]:
            self.timer.start()
            self.tick()

    def ensure_core(self):
        if self.core is None:
            self.core = CoreAudio()
        return self.core

    def devices(self):
        try:
            return self.ensure_core().devices()
        except OSError as error:
            self.error = str(error)
            return []

    def refresh(self):
        self.refresh_at = monotonic() + 1.1
        try:
            self.programs = self.ensure_core().programs(self.config["device"])
        except OSError as error:
            self.programs = {}
            self.error = str(error)
        else:
            self.error = ""

    def configure(self, **updates):
        config = {**self.config, **updates}
        if config == self.config:
            return
        self.config = config
        self.refresh_at = 0
        if config["enabled"]:
            self.start()
        else:
            self.timer.stop()
            if self.core:
                self.core.clear()
            self.publish(False, 0.0)
        self.changed.emit()

    def tick(self):
        if monotonic() >= self.refresh_at:
            self.refresh()
        program = self.config["program"]
        active = bool(program and program in self.programs)
        peak = self.core.peak(program) if active else 0.0
        self.publish(active, round(peak, 3))

    def publish(self, active, peak):
        if (active, peak) != (self.active, self.level):
            self.active, self.level = active, peak
            self.send()

    def send(self):
        self.level_changed.emit(self.active, self.level)

    def close(self):
        self.timer.stop()
        if self.core:
            self.core.close()
            self.core = None


def repair_runtime_files():
    import hashlib
    from tempfile import TemporaryDirectory
    import character_assets
    import uttu

    repaired, errors = [], []
    for name, url, _ in character_assets.RUNTIME_FILES:
        target = diagnostics.BASE / name
        expected = diagnostics.EXPECTED["assets/characters/l2d/" + name]
        try:
            if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            sources = [url]
            if url.startswith("https://cdn.jsdelivr.net/npm/"):
                sources.append(url.replace("https://cdn.jsdelivr.net/npm/", "https://unpkg.com/"))
            with TemporaryDirectory(dir=target.parent) as tmp:
                failures = []
                for index, source in enumerate(sources):
                    candidate = Path(tmp) / str(index)
                    try:
                        uttu.download_once(source, candidate)
                        if hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
                            raise ValueError("文件校验失败")
                    except Exception as exc:
                        failures.append(str(exc))
                        continue
                    candidate.replace(target)
                    repaired.append(name)
                    break
                else:
                    errors.append(f"{name}：{' / '.join(failures)}")
        except OSError as exc:
            errors.append(f"{name}：{exc}")
    return repaired, errors


class RuntimeDiagnostics(PanelDialog):
    def __init__(self, desk):
        super().__init__(desk, "运行检测", resizable=True)
        self.desk = desk
        self.resize(740, 560)
        header = QHBoxLayout()
        header.addWidget(QLabel("请将问题报告发给维护者"), 1)
        self.repair = QPushButton("修复运行环境")
        self.repair.clicked.connect(self.begin_repair)
        header.addWidget(self.repair)
        self.body.addLayout(header)
        self.repair_timer = QTimer(self)
        self.repair_timer.setInterval(200)
        self.repair_timer.timeout.connect(self.finish_repair)
        self.finished.connect(self.repair_timer.stop)
        self.report = QPlainTextEdit()
        editor_style = """
            QPlainTextEdit { background: #1e1e1e; color: #efe7da; padding: 5px;
                border: none; border-bottom: 1px solid #804526; selection-background-color: #a04b22; }
            QPlainTextEdit:focus { border-bottom: 2px solid #ed762d; }
        """
        self.report.setStyleSheet(editor_style)
        self.report.setReadOnly(True)
        self.report.setAccessibleName("运行检测报告")
        self.body.addWidget(self.report)
        buttons = QHBoxLayout()
        self.retry = QPushButton("重新检测")
        self.retry.clicked.connect(self.start)
        buttons.addWidget(self.retry)
        self.listen = QPushButton("试听语音")
        self.listen.setEnabled(False)
        self.listen.clicked.connect(lambda: self.start(play_sample=True))
        buttons.addWidget(self.listen)
        self.generate = QPushButton("生成报告")
        self.generate.clicked.connect(self.generate_report)
        buttons.addWidget(self.generate)
        buttons.addStretch()
        self.body.addLayout(buttons)
        observations = QFormLayout()
        self.picture = PanelCombo()
        self.picture.addItems(["未确认", "正常", "黑屏", "闪烁"])
        observations.addRow("实际画面", self.picture)
        self.heard = PanelCombo()
        self.heard.addItems(["未确认", "听到了", "没听到"])
        observations.addRow("试听结果", self.heard)
        from PySide6.QtCore import QSettings, QStandardPaths
        store = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
        self.draft = QSettings(str(store / "diagnostics.ini"), QSettings.Format.IniFormat, self)
        self.problem = QPlainTextEdit()
        self.problem.setStyleSheet(editor_style)
        self.problem.setFixedHeight(80)
        self.problem.setPlaceholderText("例如：切换桌面后人物消失，仍能听到语音。")
        self.problem.setTabChangesFocus(True)
        self.problem.setPlainText(self.draft.value("description", "", type=str))
        observations.addRow("请描述您遇到的问题", self.problem)
        self.body.addLayout(observations)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(400)
        self.preview_timer.timeout.connect(self.show_report)
        self.problem.textChanged.connect(self.save_description)
        self.finished.connect(self.draft.sync)
        self.summary = []
        self.picture.currentTextChanged.connect(self.show_report)
        self.heard.currentTextChanged.connect(self.show_report)
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.timer.stop)
        self.finished.connect(self.stop_sample)
        self.finished.connect(self.deleteLater)
        QTimer.singleShot(0, self, self.start)

    def begin_repair(self):
        from concurrent.futures import ThreadPoolExecutor
        self.repair.setEnabled(False)
        self.repair.setText("正在修复…")
        self.retry.setEnabled(False)
        self.listen.setEnabled(False)
        task = getattr(self.desk, "runtime_repair", None)
        if task is None or task.done():
            pool = ThreadPoolExecutor(max_workers=1)
            self.desk.runtime_repair = pool.submit(repair_runtime_files)
            pool.shutdown(wait=False)
        self.repair_task = self.desk.runtime_repair
        self.repair_timer.start()

    def finish_repair(self):
        if not self.repair_task.done():
            return
        self.repair_timer.stop()
        self.repair.setText("修复运行环境")
        try:
            repaired, errors = self.repair_task.result()
        except Exception as exc:
            repaired, errors = [], [str(exc)]
        message = "已修复 " + "、".join(repaired) if repaired else ""
        if repaired:
            message += "。请从托盘退出后重新启动软件。"
        if errors:
            message += "\n以下组件未能修复，请检查网络和目录写入权限后重试。\n" + "\n".join(errors)
        diagnostics.event("运行环境修复", message.strip() or "四个渲染组件校验正常")
        self.start()
        if errors:
            QMessageBox.warning(self, "修复未完成", message.strip())
        else:
            QMessageBox.information(self, "运行环境", message or "四个渲染组件均通过校验，无需修复。")

    def save_description(self):
        self.draft.setValue("description", self.problem.toPlainText())
        self.preview_timer.start()

    def generate_report(self):
        self.preview_timer.stop()
        self.show_report()
        from PySide6.QtWidgets import QMessageBox
        folder = diagnostics.ROOT / "reports"
        try:
            folder.mkdir(exist_ok=True)
            path = folder / datetime.now().strftime("1999DeskPaper_%Y%m%d_%H%M%S_%f.txt")
            with path.open("x", encoding="utf-8-sig") as output:
                output.write(self.report.toPlainText())
        except OSError as exc:
            QMessageBox.warning(self, "报告保存失败", f"无法写入 {folder}\n{exc}")
            return
        try:
            os.startfile(str(folder))
        except OSError:
            QMessageBox.information(self, "报告已保存", f"无法打开文件夹，请手动查看报告。\n{path}")

    def stop_sample(self):
        if hasattr(self, "token"):
            self.desk.character_stage.page().runJavaScript(
                f"window.stopRuntimeSample?.({json.dumps(self.token)})"
            )

    def show_report(self):
        if not self.summary or self.timer.isActive():
            return
        observations = [
            f"实际画面（用户确认）：{self.picture.currentText()}",
            f"试听结果（用户确认）：{self.heard.currentText()}",
        ]
        description = self.problem.toPlainText().strip()
        observations.append("问题描述：" if description else "问题描述：未填写")
        observations.extend("  " + line for line in description.splitlines())
        lines = diagnostics.format_report(self.summary, observations)
        self.report.setPlainText("\n".join(lines))

    def sample_layers(self, phase):
        token = self.token
        for title, window in (("主屏", self.desk), ("副屏", self.desk.second)):
            if window is None:
                continue
            overlay = getattr(window, "character_overlay", None)
            expected = json.dumps(getattr(window, "last_scene", {}).get("wallpaper", ""))
            views = [(title+"桌面层", window.stage)]
            if overlay:
                views.append((title+"置顶层", overlay.view))
            for key, view in views:
                def receive_layer(raw, label=key):
                    if token != self.token or not raw:
                        return
                    try:
                        sample = json.loads(raw)
                    except (ValueError, TypeError):
                        return
                    if isinstance(sample, dict):
                        self.samples.setdefault(label, {})[phase] = sample
                view.page().runJavaScript(f"window.inspectLayer?.({expected})", receive_layer)

    def start(self, *, play_sample=False):
        self.repair.setEnabled(False)
        self.summary = []
        self.play_sample = play_sample
        if play_sample:
            self.heard.setCurrentIndex(0)
        self.listen.setEnabled(False)
        self.retry.setEnabled(False)
        self.generate.setEnabled(False)
        self.report.setPlainText("正在检查本地资源和渲染状态…")
        desk = self.desk
        state = desk.state
        slug = state.get("character")
        stem = desk.current_stem()
        hidden = state.get("character_hidden", False)
        scene = getattr(desk, "diagnostic_scene", {})
        record = state.get("characters", {}).get(slug, {})
        language = record.get("voice_language", "en")
        language_label = voice.VOICE_LANGUAGES.get(language, language)
        self.lines = [
            "1999DeskPaper 运行检测",
            f"当前版本：{diagnostics.VERSION} | 程序标识：{diagnostics.build_id()}",
            datetime.now().astimezone().isoformat(timespec="seconds"),
            f"Windows {platform.version()} | PySide6 {PySide6.__version__}",
            f"模式：{'桌面壁纸' if desk.attached else '普通窗口'}",
            f"图形后端：{'SwiftShader' if '--use-angle=swiftshader' in os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '').split() else '系统默认'}",
            f"角色：{slug or '未选择'} | 造型：{stem or '未选择'}"
            + (" | 已隐藏" if hidden else ""),
        ]
        self.lines.append("【桌面挂载与任务栏】")
        self.lines.extend(desk.desktop_diagnostics())
        self.lines.append("【壁纸文件与路径】")
        project = Path(__file__).resolve().parent
        paths = getattr(desk, "wallpaper_diagnostic", {})
        for label, key in (("选中壁纸", "selected"), ("默认壁纸", "default")):
            value = paths.get(key)
            if not value:
                self.lines.append(f"{label}：未设置")
                continue
            path = Path(value)
            display = str(path.relative_to(project)) if path.is_relative_to(project) else f"项目外/{path.name}"
            self.lines.append(f"{label}：{display}（{'文件存在' if path.is_file() else '文件缺失'}）")
        self.lines.append(f"壁纸地址：{'已传给渲染页面' if scene.get('wallpaper') else '未生成'}")
        default_in_project = project / "assets" / "backgrounds" / "backgrounds" / "1_0" / "0xiangzinei.webp"
        self.lines.append(f"运行目录内的内置壁纸：{'存在' if default_in_project.is_file() else '缺失'}")
        self.wallpaper_fallback = bool(state.get("wallpaper") and
                                       not Path(state["wallpaper"]).is_file())
        self.model_expected = bool(slug and not hidden)
        self.model_missing = self.model_expected and not scene.get("model")
        self.voice_label = f"语音（{language_label}）"
        self.voice_status = "跳过：尚未选择角色"
        url = None
        if slug:
            try:
                root = Path(__file__).resolve().parent / "assets" / "characters"
                folder = voice.voice_folder(root, slug, language)
                rows = voice.load_index(folder) or voice.load_index(folder, "partial.json")
                sample = voice.choose_voice(slug, stem, root, root, allow_download=False, language=language)
                fallback = bool(sample and not rows and language != "en")
                if sample:
                    url = QUrl.fromLocalFile(str(sample[0])).toString()
                    self.voice_status = "警告：所选语言缺少本地语音，使用英文回退" if fallback else ""
                else:
                    self.voice_status = "异常：没有可播放的本地语音"
            except (OSError, ValueError, TypeError, KeyError):
                self.voice_status = "异常：语音文件或索引无法读取"
        self.partial_result = None
        try:
            self.extra = diagnostics.collect(desk, scene, stem, url)
        except Exception as error:
            self.extra = ['【扩展检测】', '扩展检测未完成 '+type(error).__name__]
        self.has_sample = bool(url)
        self.token = str(monotonic())
        self.deadline = monotonic() + 8
        self.samples = {}
        self.sample_layers(0)
        sample_delay = 4000 if self.model_expected and not self.model_missing else 800
        self.minimum_sample_ms = sample_delay + 350
        token = self.token

        def sample_end():
            if token == self.token and self.timer.isActive():
                self.sample_layers(1)

        QTimer.singleShot(sample_delay, self, sample_end)
        arguments = json.dumps([self.token, url, play_sample])
        desk.character_stage.page().runJavaScript(f"window.startRuntimeCheck?.(...{arguments})")
        self.timer.start()

    def poll(self):
        if monotonic() >= self.deadline:
            if self.partial_result:
                self.lines.append('页面检测中断或超时，保留最近一次采样')
                if self.partial_result.get('voice')=='pending':
                    self.partial_result['voice']='语音检测未完成'
            self.finish(self.partial_result)
            return
        self.desk.character_stage.page().runJavaScript(
            "JSON.stringify(window.runtimeCheck?.() ?? null)", self.receive
        )

    def receive(self, raw):
        if not self.timer.isActive() or not raw:
            return
        try:
            result = json.loads(raw)
        except (ValueError,TypeError):
            return
        if not isinstance(result,dict) or result.get('token') != self.token:
            return
        self.partial_result = result
        if result.get('elapsedMs',0)<5000 and any('检查中' in row for row in result.get('diagnostics',[])):
            return
        if (result and result["token"] == self.token and result["voice"] != "pending"
                and result["elapsedMs"] >= self.minimum_sample_ms):
            self.finish(result)

    def finish(self, result=None):
        self.timer.stop()
        result = result or {}
        self.lines.append("【壁纸与人物运行状态】")
        stage_error = self.desk.stage_problem
        if not result and self.play_sample:
            self.stop_sample()
        if not result:
            self.lines.append(f"渲染页面：异常（{stage_error or '检测未在 8 秒内返回'}）")
        wallpaper = result.get("wallpaper", "未验证")
        if self.desk.character_stage is not self.desk.stage:
            wallpaper = "角色置顶中，背景在独立桌面窗口"

        if self.wallpaper_fallback and self.desk.state.get("show_wallpaper", True):
            wallpaper += "；所选壁纸文件缺失，已尝试使用默认壁纸"
        self.lines.append(f"壁纸：{wallpaper}")
        model = result.get("model", "未验证")
        if not self.model_expected:
            model = "跳过：角色已隐藏或尚未选择"
        elif self.model_missing:
            model = "异常：缺少当前造型的模型文件"
        self.lines.append(f"L2D：{model}")
        voice_status = [self.voice_status] if self.voice_status else []
        if self.has_sample:
            voice_status.append(result.get("voice", "未验证语音解码"))
        if result:
            self.lines.append(f"渲染分辨率：{result['viewport']}")
            if self.model_expected and not self.model_missing:
                frames = result["frames"]
                duration = result["elapsedMs"]
                qualifier = "（按显示规则暂停）" if result.get("paused") else "" if frames else "（警告：采样期间没有模型帧回调）"
                self.lines.append(f"模型更新：{duration} ms 内 {frames} 次{qualifier}")
        self.lines.append("【语音与试听】")
        self.lines.append(f"{self.voice_label}：{'；'.join(voice_status)}")
        if result:
            self.lines.append(f"音频引擎：{result['audioState']}")
        try:
            self.lines.extend(diagnostics.display_report(self.desk, self.samples))
        except Exception as error:
            self.lines.extend(["【分层检测】", "分层检测未完成 " + type(error).__name__])
        self.lines.extend(self.extra)
        self.lines.append("【页面与角色渲染】")
        self.lines.extend(result.get("diagnostics") or ["未收到扩展数据，请检查 stage.html 版本和页面加载状态"])
        self.lines.append("【页面与互动事件】")
        self.lines.extend(result.get("events") or ["未记录到相关事件"])
        self.lines.append("【人物显示规则】")
        self.lines.append(f"前台状态 {self.desk.foreground_kind} | 系统界面打开 {self.desk.person_shell_open} | 节电 {self.desk.person_battery_saver} | 当前策略 {self.desk.person_mode} | 规则 {self.desk.state.get('person_modes', {})}")
        self.lines.extend(self.desk.plugins.report())
        self.lines.append("【本次启动操作统计】")
        self.lines.extend([f"{name} × {count}" for name, count in diagnostics.counts.items()] or ["尚无操作"])
        self.lines.append("【最近 60 条操作记录】")
        self.lines.extend(list(diagnostics.history) or ["尚无操作"])
        self.summary = list(self.lines)
        self.show_report()
        self.listen.setEnabled(self.has_sample and not stage_error)
        self.repair.setEnabled(True)
        self.retry.setEnabled(True)
        self.generate.setEnabled(True)


class SettingSwitch(QCheckBox):
    def __init__(self, screen_label, parent, text="显示壁纸"):
        super().__init__(text, parent)
        self.setAccessibleName(screen_label + text)
        self.setStyleSheet('QCheckBox { font-family: "Noto Serif SC", SimSun; font-size:15px; font-weight:400; color:#9f9f9f; }')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(max(15 * len(text) + 1, self.fontMetrics().horizontalAdvance(self.text())) + 45, 28)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        from PySide6.QtGui import QPainter, QColor
        from PySide6.QtCore import QRectF
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor("#9f9f9f"))
        painter.drawText(self.rect().adjusted(0, 0, -45, 0),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.text())
        x = self.width() - 35
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#d15224" if self.isChecked() else "#525252"))
        painter.drawRoundedRect(QRectF(x, 5.25, 35, 17.5), 8.75, 8.75)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(x + (20 if self.isChecked() else 2.5), 7.75, 12.5, 12.5))
        painter.end()


class LayoutButton(QPushButton):
    def paintEvent(self, event):
        from PySide6.QtGui import QColor, QPen
        color = "#ec793e" if self.underMouse() or self.hasFocus() else "#eadfcd"
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(color if self.isEnabled() else "#776e65"), 1.6))
            painter.setBrush(QColor("#221f1c"))
            for y, knob in ((9, 13), (15, 19), (21, 11)):
                painter.drawLine(7, y, 23, y)
                painter.drawEllipse(QRectF(knob - 2, y - 2, 4, 4))


class WallpaperPreview(QWidget):
    wheel_zoom = Signal(int)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.wheel_zoom.emit(round(delta / 12) or (1 if delta > 0 else -1))
            event.accept()

    changed = Signal()

    def __init__(self, image, screen_size, saved):
        super().__init__()
        self.image = image
        self.setFixedSize(screen_size.scaled(500, 280, Qt.AspectRatioMode.KeepAspectRatio))
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.zoom = max(100, min(300, saved.get("zoom", 100)))
        self.x_ratio = max(0, min(100, saved.get("x", 50)))
        self.y_ratio = max(0, min(100, saved.get("y", 50)))
        self.last_point = None

    def image_rect(self):
        scale = max(self.width() / self.image.width(), self.height() / self.image.height())
        width = self.image.width() * scale * self.zoom / 100
        height = self.image.height() * scale * self.zoom / 100
        return QRectF((self.width() - width) * self.x_ratio / 100,
                      (self.height() - height) * self.y_ratio / 100, width, height)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(self.image_rect(), self.image, QRectF(self.image.rect()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.last_point = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.last_point is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        delta = event.position() - self.last_point
        self.last_point = event.position()
        rect = self.image_rect()
        dx = rect.width() - self.width()
        dy = rect.height() - self.height()
        if dx > 0.01:
            self.x_ratio = max(0, min(100, self.x_ratio - delta.x() * 100 / dx))
        if dy > 0.01:
            self.y_ratio = max(0, min(100, self.y_ratio - delta.y() * 100 / dy))
        self.changed.emit()

    def mouseReleaseEvent(self, event):
        self.last_point = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def values(self):
        return dict(zoom=self.zoom, x=self.x_ratio, y=self.y_ratio)


def settings_tab(title):
    tab = QPushButton(title)
    tab.setCheckable(True)
    tab.setAutoDefault(False)
    tab.setCursor(Qt.CursorShape.PointingHandCursor)
    tab.setMinimumWidth(100)
    tab.setStyleSheet("""
                QPushButton { font-size:15px; font-weight:500; color:#f4ead9;
                    background:#1d1d1c; border:0; border-radius:0;
                    border-bottom:2px solid transparent; padding:7px 16px; }
                QPushButton:checked { border-bottom:2px solid #df6931; }
                QPushButton:hover { background:#302a24; }
            """)
    return tab


class WallpaperEditor:
    def __init__(self, desk):
        self.desk = desk

    def adjust_wallpaper(self, index=0, size=None):
        from PySide6.QtWidgets import QButtonGroup, QStackedWidget
        primary = QApplication.primaryScreen()
        if primary is None:
            return
        screens = [primary] + [screen for screen in QApplication.screens() if screen != primary]
        dialog = PanelDialog(self.desk, "壁纸布局")
        pages = QStackedWidget()
        tabs = QButtonGroup(dialog)
        tab_row = QHBoxLayout()
        tab_row.setSpacing(0)
        edits = {}
        for screen_index, screen in enumerate(screens[:2]):
            label = "副屏" if screen_index else "主屏"
            tab = settings_tab(label)
            tabs.addButton(tab, screen_index)
            tab_row.addWidget(tab)
            dimensions = size if screen_index == index and size is not None else screen.geometry().size()
            page, edit = self.wallpaper_page(screen_index, dimensions)
            pages.addWidget(page)
            if edit:
                edits[screen_index] = edit
        tab_row.addStretch()
        dialog.body.addLayout(tab_row)
        dialog.body.addWidget(pages)
        selected = min(index, pages.count() - 1)
        tabs.button(selected).setChecked(True)
        pages.setCurrentIndex(selected)
        actions = QHBoxLayout()
        reset = QPushButton("恢复默认")
        cancel = QPushButton("取消")
        save = QPushButton("保存")

        def select_page(screen_index):
            pages.setCurrentIndex(screen_index)
            reset.setEnabled(screen_index in edits)

        def reset_current():
            edit = edits.get(pages.currentIndex())
            if edit:
                edit[3]()

        tabs.idClicked.connect(select_page)
        select_page(selected)
        reset.clicked.connect(reset_current)
        cancel.clicked.connect(dialog.reject)
        save.clicked.connect(dialog.accept)
        save.setEnabled(bool(edits))
        for button in (reset, cancel, save):
            actions.addWidget(button)
        dialog.body.addLayout(actions)
        if dialog.exec() == dialog.DialogCode.Accepted:
            for prefix, path, preview, _, original in edits.values():
                values = preview.values()
                if values != original:
                    self.desk.state[prefix + "wallpaper_layouts"][str(path.resolve())] = values
                    diagnostics.event("保存壁纸布局", f"{'副屏' if prefix else '主屏'} {values}")
            self.desk.save_scene()
        else:
            self.desk.update_stage()
        dialog.deleteLater()

    @staticmethod
    def load_video_layout_frame(path, preview):
        from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

        player = QMediaPlayer(preview)
        sink = QVideoSink(player)
        timer = QTimer(player)
        timer.setSingleShot(True)
        player.setVideoSink(sink)
        finished = False

        def stop():
            player.stop()
            player.deleteLater()

        def receive(frame):
            nonlocal finished
            if finished or not frame.isValid():
                return
            image = frame.toImage()
            if image.isNull():
                return
            finished = True
            preview.image = QPixmap.fromImage(image)
            preview.update()
            timer.start(0)

        sink.videoFrameChanged.connect(receive)
        timer.timeout.connect(stop)
        player.errorOccurred.connect(lambda *_: timer.start(0))
        player.setSource(QUrl.fromLocalFile(str(path.resolve())))
        timer.start(4000)
        player.play()

    def wallpaper_page(self, index, size):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        prefix = "second_" if index else ""
        if not self.desk.state.get(prefix + "show_wallpaper", True):
            layout.addWidget(QLabel("请先在设置中开启该屏的显示壁纸开关"))
            return page, None
        path = Path(self.desk.state.get(prefix + "wallpaper") or self.desk.default_wallpaper)
        if not path.is_file():
            path = self.desk.default_wallpaper
        video = is_video_wallpaper(path)
        image = QPixmap(16, 9) if video else QPixmap(str(path))
        if video:
            image.fill(Qt.GlobalColor.transparent)
        if image.isNull():
            layout.addWidget(QLabel("无法读取壁纸，请重新选择图片。"))
            return page, None
        preview = WallpaperPreview(image, size, self.desk.wallpaper_layout(prefix, path))
        if video:
            self.load_video_layout_frame(path, preview)
        original = preview.values()
        row = QHBoxLayout()
        row.addWidget(preview, 0, Qt.AlignmentFlag.AlignCenter)
        rail = QWidget()
        rail.setObjectName("zoomRail")
        rail.setFixedSize(34, 192)
        rail.setStyleSheet("""
            QWidget#zoomRail { background: #171616; border-radius: 17px; }
            QPushButton { background: transparent; border: none; padding: 0; color: #e8dece; }
            QPushButton:hover { color: #ef7836; }
            QSlider { background: transparent; }
            QSlider::groove:vertical { width: 6px; border: 1px solid #847e78;
                border-radius: 4px; background: #242323; }
            QSlider::add-page:vertical { background: #df692e; border-radius: 3px; }
            QSlider::handle:vertical { height: 16px; margin: 0 -5px;
                border-radius: 8px; background: #df692e; }
        """)
        column = QVBoxLayout(rail)
        column.setContentsMargins(3, 6, 3, 6)
        column.setSpacing(2)
        zoom = QSlider(Qt.Orientation.Vertical)
        zoom.setAccessibleName("壁纸缩放")
        zoom.setRange(100, 300)
        zoom.setValue(preview.zoom)

        def step(amount):
            zoom.setValue(zoom.value() + amount)

        preview.wheel_zoom.connect(step)
        for symbol, delta in (("+", 10), ("−", -10)):
            button = QPushButton(symbol)
            button.setAccessibleName("放大" if delta > 0 else "缩小")
            button.setFixedSize(28, 24)
            button.clicked.connect(lambda checked=False, amount=delta: step(amount))
            column.addWidget(button)
            if delta > 0:
                column.addWidget(zoom, 1, Qt.AlignmentFlag.AlignHCenter)
        row.addWidget(rail, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)
        layout.addWidget(QLabel("滚轮缩放 · 按住左键拖动壁纸"))

        def refresh():
            preview.zoom = zoom.value()
            preview.update()
            target = self.desk.second if index else self.desk
            if target:
                data = json.dumps(preview.values())
                target.stage.page().runJavaScript(f"window.setWallpaperLayout?.({data})")

        def reset():
            preview.x_ratio = preview.y_ratio = 50
            zoom.setValue(100)
            refresh()

        zoom.valueChanged.connect(refresh)
        preview.changed.connect(refresh)
        return page, (prefix, path, preview, reset, original)


class AudioSettings(PanelDialog):
    def __init__(self, desk, follow):
        super().__init__(desk, "设置")
        self.follow = follow
        self.program_icons = QFileIconProvider()
        self.enabled = SettingSwitch("", self, "跟随有声书")
        self.enabled.setChecked(follow.config["enabled"])
        self.enabled.toggled.connect(lambda value: follow.configure(enabled=value))
        top_row = QHBoxLayout()
        from PySide6.QtWidgets import QButtonGroup
        top_row.setSpacing(0)
        self.tabs = QButtonGroup(self)
        self.tabs.setExclusive(True)
        for index, title in enumerate(("显示与布局", "控制", "其他", "插件")):
            tab = settings_tab(title)
            self.tabs.addButton(tab, index)
            top_row.addWidget(tab)
        self.tabs.button(0).setChecked(True)
        top_row.addStretch()
        self.diagnostics = QPushButton("检测运行")
        self.diagnostics.clicked.connect(lambda: RuntimeDiagnostics(desk).exec())
        top_row.addWidget(self.diagnostics)
        self.body.addLayout(top_row)
        self.display_page = QWidget()
        self.screen_rows = QVBoxLayout(self.display_page)
        self.screen_rows.setContentsMargins(0, 0, 0, 0)
        self.body.addWidget(self.display_page)
        self.display_divider = QWidget()
        self.display_divider.setFixedHeight(1)
        self.display_divider.setStyleSheet("background-color: rgba(239, 218, 191, 46); border: none;")
        self.body.addWidget(self.display_divider)
        self.rules_page = QWidget()
        rules_layout = QFormLayout(self.rules_page)
        rules_layout.setContentsMargins(0, 8, 0, 4)
        rules_layout.setHorizontalSpacing(32)
        rules_layout.setVerticalSpacing(9)
        rules = desk.state.get("person_modes", {})
        for key, label in (("desktop", "在桌面时"), ("window", "打开任何窗口时"),
                           ("maximized", "窗口最大化时"), ("battery_saver", "开启节电模式时")):
            combo = PanelCombo()
            combo.setAccessibleName(label)
            for value, text in (("show", "显示人物"), ("freeze", "静止人物"), ("hide", "隐藏人物")):
                combo.addItem(text, value)
            default = "freeze" if key == "battery_saver" else "show"
            selected = rules.get(key, default) if isinstance(rules, dict) else default
            combo.setCurrentIndex(max(0, combo.findData(selected)))
            combo.currentIndexChanged.connect(
                lambda _, k=key, c=combo: desk.set_person_rule(k, c.currentData()))
            rules_layout.addRow(label, combo)
        bubble_row = QHBoxLayout()
        bubble_row.setContentsMargins(0, 0, 0, 0)
        bubble_row.setSpacing(8)
        placement = self.bubble_placement = PanelCombo()
        placement.setAccessibleName("对话框位置")
        for text, value in (("不显示", "off"), ("人物右侧", "right"), ("人物下方", "lower"),
                            ("屏幕底部", "bottom")):
            placement.addItem(text, value)
        selected = placement.findData(desk.state.get("bubble_position", "right"))
        placement.setCurrentIndex(selected if selected >= 0 else 1)
        edit_bubble = LayoutButton()
        edit_bubble.setFixedSize(30, 30)
        def update_bubble_button(mode):
            edit_bubble.setAccessibleName("调整字幕位置与大小" if mode == "bottom" else "调整对话框位置")
            edit_bubble.setEnabled(mode != "off")

        edit_bubble.setCursor(Qt.CursorShape.PointingHandCursor)
        update_bubble_button(placement.currentData())

        def change_placement(_index):
            mode = placement.currentData()
            update_bubble_button(mode)
            desk.display_option("bubble_position", mode)

        placement.currentIndexChanged.connect(change_placement)
        def open_bubble_editor():
            mode = placement.currentData()
            self.accept()
            desk.adjust_bubble_layout(mode)

        edit_bubble.clicked.connect(open_bubble_editor)
        bubble_row.addWidget(placement, 1)
        bubble_row.addWidget(edit_bubble)
        rules_layout.insertRow(0, "对话框位置", bubble_row)
        bubble_divider = QWidget()
        bubble_divider.setFixedHeight(1)
        bubble_divider.setStyleSheet(self.display_divider.styleSheet())
        divider_row = QVBoxLayout()
        divider_row.setContentsMargins(0, 9, 0, 9)
        divider_row.addWidget(bubble_divider)
        rules_layout.insertRow(1, divider_row)
        self.body.addWidget(self.rules_page)
        self.desk = desk
        self.screen_signature = None
        self.fit_timer = QTimer(self)
        self.fit_timer.setSingleShot(True)
        self.fit_timer.timeout.connect(self.apply_dialog_size)
        self.screen_timer = QTimer(self)
        self.screen_timer.timeout.connect(self.refresh_screens)
        self.screen_timer.start(750)
        self.control_page = QWidget()
        control = QVBoxLayout(self.control_page)
        control.setContentsMargins(0, 4, 0, 4)
        self.startup_switch = SettingSwitch("", self.control_page, "开机自启动")
        desk.refresh_startup_action()
        self.startup_switch.setChecked(desk.startup_action.isChecked())
        desk.startup_action.toggled.connect(self.startup_switch.setChecked)
        self.startup_switch.clicked.connect(self.set_startup_enabled)
        control.addWidget(self.startup_switch, 0, Qt.AlignmentFlag.AlignLeft)
        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet(self.display_divider.styleSheet())
        control.addSpacing(12)
        control.addWidget(divider)
        control.addSpacing(12)
        recover_display = QPushButton("恢复桌面显示")
        recover_display.clicked.connect(lambda: desk.recover_desktop_display(manual=True))
        controls = QHBoxLayout()
        controls.addWidget(recover_display)
        interaction_filters = QPushButton("人物编辑设置")
        interaction_filters.clicked.connect(desk.open_interaction_filters)
        controls.addWidget(interaction_filters)
        controls.addStretch()
        control.addLayout(controls)
        self.body.addWidget(self.control_page)
        self.control_page.hide()
        self.other_page = QWidget()
        other = QVBoxLayout(self.other_page)
        other.setContentsMargins(0, 4, 0, 4)
        other.addWidget(self.enabled, 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(self.other_page)
        self.other_page.hide()
        from desk_plugins import PluginPanel
        self.plugin_page = PluginPanel(desk.plugins)
        self.body.addWidget(self.plugin_page)
        self.plugin_page.hide()
        self.tabs.idClicked.connect(self.select_tab)
        self.audio_box = QWidget()
        stack = QVBoxLayout(self.audio_box)
        stack.setContentsMargins(0, 0, 0, 0)
        other.addWidget(self.audio_box)
        form = QFormLayout()
        self.device = PanelCombo()
        self.device.currentIndexChanged.connect(self.select_device)
        form.addRow("输出设备", self.device)
        self.program = PanelCombo()
        self.program.currentIndexChanged.connect(self.select_program)
        form.addRow("监听程序", self.program)
        self.mouth = PanelCombo()
        stem = desk.current_stem()
        mouth_options.cache_clear()
        self.mouth.addItem("跟随默认动作", "")
        for key, (label, _) in mouth_options(stem, str(Path(__file__).parent / "assets" / "characters")).items():
            self.mouth.addItem(label, key)
        selected = follow.config["mouths"].get(stem, "")
        self.mouth.setCurrentIndex(max(0, self.mouth.findData(selected)))
        self.mouth.setEnabled(self.mouth.count() > 1)
        def select_mouth(_):
            mouths = dict(follow.config["mouths"])
            mouths[stem] = self.mouth.currentData() or ""
            follow.configure(mouths=mouths)
            follow.send()
        self.mouth.currentIndexChanged.connect(select_mouth)
        form.addRow("说话动作", self.mouth)
        self.expression = PanelCombo()
        expression_options.cache_clear()
        self.expression.addItem("跟随说话动作", "")
        for key, (label, _) in expression_options(stem, str(Path(__file__).parent / "assets" / "characters")).items():
            self.expression.addItem(label, key)
        selected_face = follow.config["expressions"].get(stem, "")
        self.expression.setCurrentIndex(max(0, self.expression.findData(selected_face)))
        self.expression.setEnabled(self.expression.count() > 1)
        def select_expression(_):
            expressions = dict(follow.config["expressions"])
            expressions[stem] = self.expression.currentData() or ""
            follow.configure(expressions=expressions)
            follow.send()
        self.expression.currentIndexChanged.connect(select_expression)
        form.addRow("说话表情", self.expression)
        stack.addLayout(form)

        row = QHBoxLayout()
        self.meter = QProgressBar()
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.meter.setAccessibleName("所选程序音量")
        self.meter.setStyleSheet(
            "QProgressBar { background: #282522; border: 1px solid #675143; min-height: 8px; }"
            "QProgressBar::chunk { background: #d87843; }"
        )
        row.addWidget(self.meter, 1)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.reload)
        row.addWidget(refresh)
        stack.addLayout(row)
        self.status = QLabel()
        self.status.setObjectName("panelStatus")
        self.status.setWordWrap(True)
        stack.addWidget(self.status)
        self.follow.level_changed.connect(self.update_meter)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.reload)
        self.enabled.toggled.connect(self.show_audio)
        self.refresh_screens()
        self.show_audio(self.enabled.isChecked())

    def set_startup_enabled(self, enabled):
        self.desk.toggle_startup(enabled)
        self.startup_switch.setChecked(self.desk.startup_action.isChecked())

    def select_tab(self, index):
        self.display_page.setVisible(index == 0)
        self.display_divider.setVisible(index == 0)
        self.rules_page.setVisible(index == 0)
        if index != 0:
            self.desk.person_rule_preview = None
            self.desk.check_person_mode()
        self.control_page.setVisible(index == 1)
        if index == 1:
            self.desk.refresh_startup_action()
            self.startup_switch.setChecked(self.desk.startup_action.isChecked())
        self.other_page.setVisible(index == 2)
        self.plugin_page.setVisible(index == 3)
        self.show_audio(self.enabled.isChecked())

    def refresh_screens(self):
        from math import gcd
        primary = QApplication.primaryScreen()
        screens = [primary] + [s for s in QApplication.screens() if s != primary] if primary else []
        signature = [(s.name(), s.geometry().size(), s.devicePixelRatio()) for s in screens[:2]]
        if self.screen_signature == signature:
            return
        self.screen_signature = signature
        while self.screen_rows.count():
            row = self.screen_rows.takeAt(0).widget()
            row.hide()
            row.deleteLater()
        self.backgrounds = []
        for i, (_, size, scale) in enumerate(signature):
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 3, 0, 3)
            w, h = round(size.width()*scale), round(size.height()*scale)
            factor = gcd(w, h) or 1
            label = "副屏" if i else "主屏"
            layout.addWidget(QLabel(f"{label}    {w} × {h}    {w//factor}:{h//factor}"))
            key = "second_show_wallpaper" if i else "show_wallpaper"
            switch = SettingSwitch(label, row)
            switch.setChecked(bool(self.desk.state.get(key, True)))
            switch.toggled.connect(lambda on, k=key: self.desk.display_option(k, on))
            adjust = LayoutButton()
            adjust.setFixedSize(30, 30)
            adjust.setCursor(Qt.CursorShape.PointingHandCursor)
            adjust.setAccessibleName(label + "壁纸调整布局")
            adjust.setEnabled(switch.isChecked())
            switch.toggled.connect(adjust.setEnabled)
            adjust.clicked.connect(lambda checked=False, index=i, dimensions=size:
                                   WallpaperEditor(self.desk).adjust_wallpaper(index, dimensions))
            layout.addWidget(adjust)
            layout.addStretch()
            self.backgrounds.append(switch)
            layout.addWidget(switch)
            self.screen_rows.addWidget(row)
        self.fit_dialog()

    def fit_dialog(self):
        self.apply_dialog_size()
        # Recheck after Qt has propagated the child visibility changes.
        self.fit_timer.start(0)

    def apply_dialog_size(self):
        for widget in (self.audio_box, self.other_page, self.display_page):
            widget.layout().invalidate()
            widget.layout().activate()
            widget.updateGeometry()
        self.body.invalidate()
        self.layout().invalidate()
        self.layout().activate()
        self.resize(max(466, self.sizeHint().width()), self.sizeHint().height())

    def show_audio(self, enabled):
        self.audio_box.setVisible(enabled)
        if enabled and self.tabs.checkedId() == 2:
            self.reload()
            self.refresh_timer.start(1500)
        else:
            self.refresh_timer.stop()
        self.fit_dialog()

    def populate(self, combo, items, current, *, icons=False):
        old = [(combo.itemText(i), combo.itemData(i), combo.itemData(i, Qt.ItemDataRole.UserRole + 1))
               for i in range(combo.count())]
        if old == items and combo.currentData() == current:
            return
        combo.blockSignals(True)
        try:
            combo.clear()
            for label, key, detail in items:
                combo.addItem(label, key)
                if detail:
                    index = combo.count() - 1
                    combo.setItemData(index, detail, Qt.ItemDataRole.UserRole + 1)
                    if icons:
                        combo.setItemIcon(index, self.program_icons.icon(QFileInfo(detail)))
            combo.setCurrentIndex(max(0, combo.findData(current)))
        finally:
            combo.blockSignals(False)

    def reload(self):
        follow = self.follow
        wanted = follow.config["device"]
        devices = follow.devices()
        device_items = [("跟随系统默认输出", "", None)]
        device_items += [(name, key, None) for key, name in devices]
        if wanted and all(key != wanted for key, _ in devices):
            device_items.append(("已选设备未连接", wanted, None))
        self.populate(self.device, device_items, wanted)

        follow.refresh()
        program = follow.config["program"]
        items = [("请选择播放程序", "", None)]
        options = sorted(follow.programs.items(), key=lambda pair: pair[1][0].casefold())
        labels = [name for _, (name, _) in options]
        for key, (name, path) in options:
            label = f"{name} · {path}" if labels.count(name) > 1 and path else name
            items.append((label, key, path or None))
        if program and program not in follow.programs:
            name = follow.config["label"] or "已选程序"
            items.append((f"{name}（未检测到）", program, None))
        self.populate(self.program, items, program, icons=True)
        self.update_meter(follow.active, follow.level)

    def select_device(self, _):
        self.follow.configure(device=self.device.currentData() or "")
        self.reload()

    def select_program(self, _):
        key = self.program.currentData() or ""
        name = self.follow.programs.get(key, ("", ""))[0]
        self.follow.configure(program=key, label=name)
        self.update_meter(self.follow.active, self.follow.level)

    def update_meter(self, active, level):
        self.meter.setValue(round(level * 100) if active else 0)
        config = self.follow.config
        if self.follow.error:
            message = self.follow.error
        elif not config["program"] or config["program"] not in self.follow.programs:
            message = "先让有声书播放一小段，再选择它的程序。"
        elif config["enabled"]:
            message = "正在跟随所选程序的声音。"
        else:
            message = "已选好程序。开启「跟随有声书」即可联动口型。"
        self.status.setText(message)
