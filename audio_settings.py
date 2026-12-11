"""Settings and lifetime for desktop audio that controls the avatar's mouth."""
from time import monotonic
import json
from pathlib import Path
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


from PySide6.QtCore import QFileInfo, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileIconProvider, QFormLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
)

from desktop_audio import CoreAudio
from library import PanelDialog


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


class AudioSettings(PanelDialog):
    def __init__(self, desk, follow):
        super().__init__(desk, "设置")
        self.follow = follow
        self.program_icons = QFileIconProvider()
        self.resize(466, 350)
        self.enabled = QCheckBox("跟随有声书")
        self.enabled.setChecked(follow.config["enabled"])
        self.enabled.toggled.connect(lambda value: follow.configure(enabled=value))
        self.body.addWidget(self.enabled)
        form = QFormLayout()
        self.device = QComboBox()
        self.device.currentIndexChanged.connect(self.select_device)
        form.addRow("输出设备", self.device)
        self.program = QComboBox()
        self.program.currentIndexChanged.connect(self.select_program)
        form.addRow("监听程序", self.program)
        self.mouth = QComboBox()
        stem = desk.current_stem()
        mouth_options.cache_clear()
        self.mouth.addItem("跟随默认动作", "")
        for key, (label, _) in mouth_options(stem, str(Path(__file__).parent / "assets" / "characters")).items():
            self.mouth.addItem(label, key)
        selected = follow.config["mouths"].get(stem, "")
        self.mouth.setCurrentIndex(max(0, self.mouth.findData(selected)))
        self.mouth.setEnabled(self.mouth.count() > 1)
        self.mouth.setToolTip("选择网站「说话」栏对应的动作，嘴巴开合跟随音频" if self.mouth.count() > 1 else "当前造型尚无已下载的说话动作")
        def select_mouth(_):
            mouths = dict(follow.config["mouths"])
            mouths[stem] = self.mouth.currentData() or ""
            follow.configure(mouths=mouths)
            follow.send()
        self.mouth.currentIndexChanged.connect(select_mouth)
        form.addRow("说话动作", self.mouth)
        self.expression = QComboBox()
        expression_options.cache_clear()
        self.expression.addItem("跟随说话动作", "")
        for key, (label, _) in expression_options(stem, str(Path(__file__).parent / "assets" / "characters")).items():
            self.expression.addItem(label, key)
        selected_face = follow.config["expressions"].get(stem, "")
        self.expression.setCurrentIndex(max(0, self.expression.findData(selected_face)))
        self.expression.setEnabled(self.expression.count() > 1)
        self.expression.setToolTip("选择阅读时的眼睛、眉毛等表情" if self.expression.count() > 1 else "当前造型暂无可用的表情资源")
        def select_expression(_):
            expressions = dict(follow.config["expressions"])
            expressions[stem] = self.expression.currentData() or ""
            follow.configure(expressions=expressions)
            follow.send()
        self.expression.currentIndexChanged.connect(select_expression)
        form.addRow("说话表情", self.expression)
        self.body.addLayout(form)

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
        self.body.addLayout(row)
        self.status = QLabel()
        self.status.setObjectName("panelStatus")
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)
        self.follow.level_changed.connect(self.update_meter)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.reload)
        self.refresh_timer.start(1500)
        self.reload()

    def populate(self, combo, items, current, *, icons=False):
        old = [(combo.itemText(i), combo.itemData(i), combo.itemData(i, Qt.ItemDataRole.ToolTipRole))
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
                    combo.setItemData(index, detail, Qt.ItemDataRole.ToolTipRole)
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
