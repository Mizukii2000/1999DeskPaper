"""Declarative desktop plugins and checksum-verified official packages."""
from importlib import import_module, invalidate_caches
from hashlib import sha256
from tempfile import TemporaryDirectory
import json
import re
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)
import desk_diagnostics as diag

OFFICIAL_MANIFESTS = {
    "local_music": {'id': 'deskpaper-music', 'name': '音乐播放器', 'author': '1999DeskPaper', 'version': '1.1.0', 'minAppVersion': '1.3.0', 'apiVersion': 1, 'description': '可以导入本地歌曲、创建歌单，也能播放内置的「箱中气候」。开启自动播放后，每次打开 1999DeskPaper 都会自动放歌。', 'feature': 'local_music', 'slot': 'top-left', 'permissions': ['music.local', 'menu.button'], 'button': '♫', 'menuPosition': 'before-wallpaper'},
}

WEATHER_ASSETS = {
    'playlist.json': (2560, 'bfd25fe545d85b26f10b433981f9a136a8034649cd9625e891605033b6d158c2'),
    '01.flac': (16655454, 'df4d019a237f9dd3ca5e01de77df0648d6e9bbe5bad03292ed988d981ace5acb'),
    '01-intro.flac': (17816838, '9662ff229d35a2a62c8e2facc67cec9bbddaeee5cfbe966c321af47932cc571a'),
    '02.flac': (17508900, 'd94297c4eeb254a950cc90da36fb1ccf276a67e8e087029a32af943129c5a960'),
    '02-intro.flac': (18751093, 'bbd1944c10fd33b9781cb840316d5d8ba9cf1bb4d1ee140c6e2b9ca332d6ecfa'),
    '06.flac': (20325066, '472c08fb1275dde9f67947a338ce4ed64ff168b207dd62a6d1189c6512be31fe'),
    '06-intro.flac': (21758211, '0fe156757eb7f6627e2012e1c8a4813af4ebec9a5e755e4a6bed00e3dd352912'),
    '07.flac': (15475247, '3a76bd59f00fd78b026f6def11c3c97d388f0055275d848adb0836bf2635db91'),
    '07-intro.flac': (16560048, '3d623111e0b78438fa9f6d37f185418c9cec7b3c2e3e5bf677882b8b3872ed5e'),
    '08.flac': (12549448, '45b50768e8880804fd16b11fa0b812a89cdc2881c75dc6b2f05d88ba0f292725'),
    '08-intro.flac': (13272985, '2605ea2804d75eead7f78e228f1167ab75ab3433f5b00a29740822d8e5059f61'),
    '09.flac': (17410947, '6a4434e29e9db4277d4e796304c7677b76f06be07b89ee6e6dfa1cf284f49359'),
    '09-intro.flac': (18617860, '7bb611b726a4ac0679a221f584456976c9c9c3deba95d39171e1e7ee517bbc61'),
    '10.flac': (20075802, 'e01a2fe26aea5e231e1c5084056e5aaa6840bf2ce22db4f259145c64fb5c1277'),
    '10-intro.flac': (21534286, '3a2db635526366383ef45bfe5ebf7a9a15580dd77422180ace4114e6b04563f4'),
}

ID = re.compile(r"[a-z][a-z0-9]{1,23}(?:-[a-z0-9]{1,24}){1,3}")
SLOTS = {"top-left": "左上", "bottom-left": "左下", "bottom-right": "右下",
         "middle-left": "左中", "middle-right": "右中"}
LIMIT = 16384
MENU = "menu.button"
CLICK = "character.click"
WIDGET = "desktop.widget"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def version(value):
    require(type(value) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", value),
            "版本号应为三个整数，如 1.3.0")
    return tuple(map(int, value.split(".")))


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "JSON 存在重复字段")
    return result


def parse(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def bundled_id(feature):
    manifest = OFFICIAL_MANIFESTS.get(feature) if isinstance(feature, str) else None
    require(manifest, "不支持的宿主插件能力")
    return manifest["id"]


def bundled_extension(feature):
    return import_module(f"plugins.{bundled_id(feature)}.code")


def validate(m):
    if type(m) is dict and "feature" in m:
        bundled_id(m["feature"])
        official = OFFICIAL_MANIFESTS[m["feature"]]
        if m.get("version") in ("1.1.1", "1.1.2"):
            minimum = "1.5.2" if m["version"] == "1.1.2" else "1.3.1"
            official = dict(official, version=m["version"], minAppVersion=minimum)
        require(version(official["minAppVersion"]) <= version(diag.VERSION.lstrip("v")), "请先升级主程序")
        comparable = dict(m)
        if m.get("version") == "1.0.0" and m.get("minAppVersion") == "1.2.1":
            comparable.update(version=official["version"], minAppVersion=official["minAppVersion"])
        require(comparable.keys() == official.keys()
                and all(comparable[key] == value for key, value in official.items() if key != "description")
                and type(m["description"]) is str and 0 < len(m["description"]) <= 160,
                "官方插件清单与当前程序版本不匹配")
        return official
    limits = dict(id=80, name=32, author=32, description=160, text=60, button=2, onClick=60)
    require(type(m) is dict and not (m.keys() - limits.keys() -
            {"version", "minAppVersion", "apiVersion", "permissions", "slot", "menuPosition"}), "清单格式错误或存在未知字段")
    for key, limit in limits.items():
        if key in ("button", "onClick") and key not in m:
            continue
        value = m.get(key)
        require(type(value) is str and 0 < len(value) <= limit and value.isprintable()
                and value.strip() == value, f"{key} 应为 1–{limit} 个可打印字符，首尾不能有空格")
    require(ID.fullmatch(m["id"]), "插件 ID 格式错误，请使用 author-name")
    version(m.get("version"))
    require(version(m.get("minAppVersion")) <= version(diag.VERSION.lstrip("v")), "请先升级主程序")
    require(type(m.get("apiVersion")) is int and m["apiVersion"] == 1, "不支持的插件 API 版本")
    require(type(m.get("slot")) is str and m["slot"] in SLOTS, "不支持的组件位置")
    require(m.get("menuPosition", "before-toggle") in ("before-wallpaper", "before-toggle")
            and ("menuPosition" not in m or "button" in m), "菜单位置无效或缺少按钮")
    permissions = [WIDGET]
    if "button" in m:
        permissions.append(MENU)
    if "onClick" in m:
        permissions.append(CLICK)
    require("&" not in m.get("button", ""), "按钮不能含 & 快捷键")
    requested = m.get("permissions")
    require(type(requested) is list and all(type(x) is str for x in requested)
            and sorted(requested) == sorted(permissions), "权限与功能不匹配，或存在重复权限")
    for key in ("text", "onClick"):
        rest = re.sub(r"\{(time|date|count)\}", "", m.get(key, ""))
        require("{" not in rest and "}" not in rest, "不支持的占位符")
    return m


def official_files(pid, plugin_version):
    prefix = f"plugins/{pid}/code/"
    return {path.removeprefix(prefix): diag.plugin_digest(path, plugin_version) for path in diag.EXPECTED
            if path.startswith(prefix)}


def read_package(path, *, include_code=False):
    maximum = 512 * 1024
    compressed_size = path.stat().st_size
    require(compressed_size <= maximum + sum(size for size, _ in WEATHER_ASSETS.values()),
            "插件 ZIP 过大")
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        by_name = {item.orig_filename: item for item in entries}
        require(len(entries) == len(by_name) and "manifest.json" in by_name, "插件 ZIP 清单缺失或存在重名文件")
        item = by_name["manifest.json"]
        require(not item.flag_bits & 1 and item.compress_type in (0, 8)
                and (item.external_attr >> 16) & 0o170000 in (0, 0o100000)
                and 0 < item.file_size <= LIMIT, "清单必须是未加密的普通文件，最大 16 KiB")
        manifest = validate(parse(archive.read(item)))
        payload = {}
        if "feature" in manifest:
            files = official_files(manifest["id"], manifest["version"])
            audio = WEATHER_ASSETS if manifest["version"] in ("1.1.1", "1.1.2") else {}
            require(files and set(by_name) == {"manifest.json", *("code/" + name for name in files),
                                               *("weather/" + name for name in audio)},
                    "请重新下载最新版官方插件 ZIP")
            for name, digest in files.items():
                item = by_name["code/" + name]
                require(not item.flag_bits & 1 and item.compress_type in (0, 8)
                        and (item.external_attr >> 16) & 0o170000 in (0, 0o100000)
                        and 0 < item.file_size <= maximum, "官方插件 ZIP 文件无效")
                contents = archive.read(item)
                require(sha256(contents).hexdigest() == digest, "官方插件文件校验失败")
                payload[name] = contents
            for name, (size, _) in audio.items():
                member = by_name["weather/" + name]
                require(member.compress_type == zipfile.ZIP_STORED and not member.flag_bits & 1
                        and (member.external_attr >> 16) & 0o170000 in (0, 0o100000)
                        and member.file_size == size and member.compress_size == size,
                        "箱中气候资源格式不正确")
        else:
            require(compressed_size <= 65536 and set(by_name) == {"manifest.json"},
                    "普通插件 ZIP 最多 64 KiB，且只允许包含 manifest.json")
        return (manifest, payload) if include_code else manifest


def install_weather(path, app_root):
    app_root = app_root.resolve()
    parent = app_root
    for name in ("assets", "music"):
        parent = parent / name
        require(not parent.is_symlink() and not parent.is_junction()
                and (not parent.exists() or parent.is_dir()), "音乐资源路径必须是普通目录")
        parent.mkdir(exist_ok=True)
    destination = parent / "suitcase-weather"
    require(not destination.is_symlink() and not destination.is_junction()
            and (not destination.exists() or destination.is_dir()), "箱中气候路径必须是普通目录")
    with TemporaryDirectory(prefix=".weather-", dir=parent) as temp, zipfile.ZipFile(path) as archive:
        stage = Path(temp)
        for name, (expected_size, expected_hash) in WEATHER_ASSETS.items():
            entry = archive.getinfo("weather/" + name)
            require(entry.file_size == expected_size and entry.compress_type == zipfile.ZIP_STORED,
                    "箱中气候资源大小不正确")
            digest = sha256()
            with archive.open(entry) as original, (stage / name).open("xb") as output:
                while block := original.read(1024 * 1024):
                    digest.update(block)
                    output.write(block)
            require(digest.hexdigest() == expected_hash, "箱中气候资源校验失败")
        if not destination.exists():
            destination.mkdir()
        for name in WEATHER_ASSETS:
            target = destination / name
            require(not target.is_symlink() and not target.is_junction()
                    and (not target.exists() or target.is_file()), "箱中气候目标文件无效")
        # Keep existing local tracks and install the catalog after the audio files.
        for name in sorted(WEATHER_ASSETS, key=lambda name: name == "playlist.json"):
            target = destination / name
            if not target.exists():
                (stage / name).replace(target)


class Plugins:
    def __init__(self, desk, bar, directory=None):
        self.desk, self.bar = desk, bar
        self.root = directory or diag.ROOT / "plugins"
        self.safe = "--safe-mode" in sys.argv
        self.items, self.active, self.errors = {}, {}, []
        self.timer = QTimer(desk)
        self.timer.timeout.connect(self.tick)
        try:
            if self.root.exists():
                self.check_root()
                self.load_records()
        except (OSError, ValueError):
            self.errors.append("无法读取 plugins 目录")
        if not self.safe:
            for pid, record in self.items.items():
                if record["enabled"]:
                    try:
                        self.activate(record, app_startup=True)
                    except Exception as exc:
                        self.disable_failed(pid, exc)
        if self.active:
            self.refresh()

    def check_root(self):
        if self.root.is_symlink() or self.root.is_junction() or not self.root.is_dir():
            raise OSError("plugins 必须是普通目录")

    def plugin_directory(self, pid, *, create=False):
        require(ID.fullmatch(pid), "插件 ID 格式错误")
        self.check_root()
        path = self.root / pid
        require(not path.is_symlink() and not path.is_junction()
                and (not path.exists() or path.is_dir()), "插件存储位置必须是普通目录")
        if create:
            path.mkdir(exist_ok=True)
        return path

    def prepare_bundled_plugin(self, manifest, directory, payload=None):
        pid = bundled_id(manifest["feature"])
        code = directory / "code"
        require(not code.is_symlink() and not code.is_junction()
                and (not code.exists() or code.is_dir()), "插件代码目录必须是普通目录")
        files = official_files(pid, manifest["version"])
        require(files, "缺少官方插件校验信息")
        if payload is not None:
            require(set(payload) == set(files) and
                    all(sha256(data).hexdigest() == files[name] for name, data in payload.items()),
                    "官方插件文件校验失败")
            code.mkdir(exist_ok=True)
        for name, digest in files.items():
            target = code / name
            require(not target.is_symlink() and not target.is_junction()
                    and (not target.exists() or target.is_file()), "插件文件必须是普通文件")
            if target.is_file() and sha256(target.read_bytes()).hexdigest() == digest:
                continue
            require(payload is not None, "插件代码缺失或损坏，请重新下载官方插件 ZIP 并导入")
            output = QSaveFile(str(target))
            data = payload[name]
            if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(data) != len(data) or not output.commit():
                raise OSError(output.errorString())
        require({p.name for p in code.iterdir() if p.name != "__pycache__"} == set(files),
                "官方插件代码目录中存在未知文件")
        invalidate_caches()

    def load_records(self):
        installed = self.root / "installed"
        require(not installed.is_symlink() and not installed.is_junction(), "插件存储目录不能是链接")
        ids = {p.stem for p in self.root.glob("*.json")} | {p.name for p in installed.glob("*")}
        ids.update(p.name for p in self.root.iterdir() if (p / "record.json").is_file())
        for pid in sorted(ids):
            if not ID.fullmatch(pid):
                continue
            try:
                legacy = self.root / (pid + ".json")
                directory = self.plugin_directory(pid)
                old_directory = installed / pid
                if not directory.exists() and old_directory.is_dir() and (old_directory / "record.json").is_file():
                    require(not old_directory.is_symlink() and not old_directory.is_junction(),
                            "旧插件目录不能是链接")
                    old_directory.rename(directory)
                path = directory / "record.json"
                source = path if path.exists() or path.is_symlink() else legacy
                if not source.exists() and not source.is_symlink():
                    continue
                require(not source.is_symlink() and source.is_file() and source.stat().st_size <= 32768,
                        "无效的插件记录")
                record = parse(source.read_bytes())
                require(type(record) is dict and set(record) == {"manifest", "enabled", "slot"}
                        and type(record["enabled"]) is bool and record["slot"] in SLOTS
                        and validate(record["manifest"])["id"] == pid, "插件记录不匹配")
                if source == legacy:
                    path = self.plugin_directory(pid, create=True) / "record.json"
                    legacy.rename(path)
                if "feature" in record["manifest"]:
                    previous_manifest = record["manifest"]
                    record["manifest"] = validate(previous_manifest)
                    self.prepare_bundled_plugin(record["manifest"], path.parent)
                    extension = bundled_extension(record["manifest"]["feature"])
                    prepare_storage = getattr(extension, "prepare_storage", None)
                    if prepare_storage:
                        prepare_storage(path.parent)
                self.items[pid] = record
                if "feature" in record["manifest"] and previous_manifest != record["manifest"]:
                    self.save(record)
            except Exception as exc:
                self.errors.append(f"{pid}：{type(exc).__name__}，请检查插件记录")

    def save(self, record):
        pid = record["manifest"]["id"]
        self.root.mkdir(exist_ok=True)
        path = self.plugin_directory(pid, create=True) / "record.json"
        require(not path.is_symlink() and (pid in self.items or not path.exists()), "同名文件已存在或为链接")
        if "feature" in record["manifest"]:
            self.prepare_bundled_plugin(record["manifest"], path.parent)
        data = json.dumps(record, ensure_ascii=False, indent=2).encode()
        file = QSaveFile(str(path))
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(data) != len(data) or not file.commit():
            raise OSError(file.errorString())

    def check(self, record):
        if not record["enabled"]:
            return
        m = record["manifest"]
        for pid, other in self.items.items():
            if pid == m["id"] or not other["enabled"]:
                continue
            name = other["manifest"]["name"]
            if not m.get("feature") and not other["manifest"].get("feature"):
                require(record["slot"] != other["slot"], f"位置被「{name}」占用，请先调整位置")
            if "button" in m:
                require(m["button"].casefold() != other["manifest"].get("button", "").casefold(),
                        f"按钮与「{name}」重名，请停用其中一个")

    def activate(self, record, *, app_startup=False):
        self.check(record)
        m = record["manifest"]
        pid = m["id"]
        if "feature" in m:
            self.root.mkdir(exist_ok=True)
            directory = self.plugin_directory(pid, create=True)
            self.prepare_bundled_plugin(m, directory)
            extension = bundled_extension(m["feature"])
            runtime = extension.create_runtime(self.desk, directory, app_startup=app_startup)
            self.active[pid] = dict(label=None, button=None, runtime=runtime, record=record)
            self.add_button(pid, m, runtime.open, button=extension.create_button(self.desk, m))
            return
        label = QLabel(self.desk)
        entry = self.active[pid] = dict(label=label, button=None, count=0, until=0, visible=True, record=record)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        label.setStyleSheet("background:rgba(25,23,21,175);color:#f5e6d1;border-radius:6px;padding:8px 12px;font-size:16px")
        label.setMaximumWidth(280)
        label.setWordWrap(True)
        if "button" in m:
            self.add_button(pid, m, lambda: self.toggle(pid))
        self.draw(entry)

    def add_button(self, pid, manifest, callback, *, button=None):
        b = button
        if b is None:
            b = QPushButton(manifest["button"], self.desk.menu)
            b.setObjectName("menuIcon")
            b.setFixedSize(42, 42)
            b.setAccessibleName(manifest["name"])
            b.setStyleSheet("color:#efd6b8;font-size:13px")
        self.active[pid]["button"] = b
        b.clicked.connect(callback)
        if manifest.get("menuPosition") == "before-wallpaper":
            index = self.bar.indexOf(self.desk.actions[0])
        else:
            index = self.bar.count() - 1
        self.bar.insertWidget(index, b)
        b.setVisible(not self.desk.actions[0].isHidden())
        self.desk.actions.append(b)

    def remove_ui(self, pid):
        entry = self.active.pop(pid, None)
        if not entry:
            return
        if entry.get("runtime"):
            entry["runtime"].close()
        b = entry["button"]
        if b and b in self.desk.actions:
            self.desk.actions.remove(b)
            self.bar.removeWidget(b)
        for widget in (b, entry["label"]):
            if widget:
                widget.hide()
                widget.deleteLater()

    def refresh(self):
        if any(entry["label"] is not None for entry in self.active.values()):
            self.timer.start(500)
        else:
            self.timer.stop()
        self.desk.position_menu()

    def change(self, pid, record, *, payload=None):
        old = self.items.get(pid)
        if record is None:
            directory = self.plugin_directory(pid)
            expected = self.root.resolve() / pid
            require(directory.resolve() == expected, "插件目录超出安装范围")
            if old and "feature" in old["manifest"]:
                extension = bundled_extension(old["manifest"]["feature"])
                prepare_storage = getattr(extension, "prepare_storage", None)
                if prepare_storage:
                    prepare_storage(directory)
            self.remove_ui(pid)
            try:
                if directory.is_dir():
                    shutil.rmtree(directory)
            except OSError:
                if old and old["enabled"] and not self.safe and (directory / "record.json").is_file():
                    self.activate(old)
                self.refresh()
                raise
            self.items.pop(pid)
        else:
            self.check(record)
            require(not self.safe or not record["enabled"], "安全模式下请先停用插件")
            if payload is not None and "feature" in record["manifest"]:
                self.root.mkdir(exist_ok=True)
                directory = self.plugin_directory(pid, create=True)
                self.prepare_bundled_plugin(record["manifest"], directory, payload)
            self.remove_ui(pid)
            try:
                if record["enabled"]:
                    self.activate(record)
                self.save(record)
            except Exception:
                self.remove_ui(pid)
                if old and old["enabled"] and not self.safe:
                    self.activate(old)
                self.refresh()
                raise
            self.items[pid] = record
        self.refresh()
        diag.event("插件变更", pid + (" 删除" if record is None else " 启用" if record["enabled"] else " 停用"))

    def disable_failed(self, pid, exc):
        self.remove_ui(pid)
        self.items[pid]["enabled"] = False
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        try:
            self.save(self.items[pid])
        except Exception:
            reason += "（停用状态未保存）"
        self.errors.append(f"{pid} 已停用：{reason}")
        diag.event("插件异常", pid)

    def draw(self, entry):
        if entry["label"] is None:
            return
        from time import monotonic
        m = entry["record"]["manifest"]
        label = entry["label"]
        template = m["onClick"] if entry["until"] > monotonic() else m["text"]
        now = datetime.now()
        text = template.replace("{time}", now.strftime("%H:%M:%S")).replace("{date}", now.strftime("%Y-%m-%d")).replace("{count}",str(entry["count"]))
        slot = entry["record"]["slot"]
        width, height = self.desk.width(), self.desk.height()
        if label.text() != text:
            label.setText(text)
            label.adjustSize()
        x = 24 if slot.endswith("left") else width-label.width()-24
        y = 80 if slot.startswith("top") else height-label.height()-90 if slot.startswith("bottom") else (height-label.height())//2
        label.move(max(0,x), max(0,y))
        label.setVisible(entry["visible"])

    def tick(self):
        for pid, entry in list(self.active.items()):
            try:
                self.draw(entry)
            except Exception as exc:
                self.disable_failed(pid, exc)
                self.refresh()

    def toggle(self, pid):
        if pid in self.active:
            self.active[pid]["visible"] ^= True
            self.tick()

    def clicked(self):
        from time import monotonic
        for entry in self.active.values():
            if "onClick" in entry["record"]["manifest"]:
                entry["count"] += 1
                entry["until"] = monotonic() + 3
        self.tick()

    def report(self):
        yield "【插件】"
        yield f"API 1 | 安全模式 {self.safe} | 已安装 {len(self.items)} | 运行中 {len(self.active)}"
        for pid, item in self.items.items():
            state = "运行中" if pid in self.active else "安全模式跳过" if item["enabled"] else "已停用"
            yield f"{pid} v{item['manifest']['version']} | {state} | {item['slot']} | {', '.join(item['manifest']['permissions'])}"
        for error in self.errors:
            yield "警告：" + error


class PluginPanel(QWidget):
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,6,0,0)
        row = QHBoxLayout()
        self.status = QLabel()
        row.addWidget(self.status,1)
        add = QPushButton("导入插件")
        add.clicked.connect(lambda: self.run("import"))
        row.addWidget(add)
        layout.addLayout(row)
        self.list = QListWidget()
        self.list.setFixedHeight(165)
        self.list.setStyleSheet("QListWidget{background:#191817;border:0;outline:0;color:#eee1cd} QListWidget::item{padding:8px;outline:0} QListWidget::item:selected{background:#402b21;border-left:2px solid #ed762d}")
        self.list.currentRowChanged.connect(self.select)
        layout.addWidget(self.list)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        self.info.setFixedSize(450,145)
        layout.addWidget(self.info)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.plugin_menu)
        self.populate()

    def populate(self, pid=None):
        from audio_settings import SettingSwitch
        mgr = self.manager
        self.status.setText(("安全模式 · " if mgr.safe else "") + f"已安装 {len(mgr.items)} · 运行中 {len(mgr.active)}" +
                            (" · 有异常，请检测运行" if mgr.errors else ""))
        self.list.clear()
        self.ids = sorted(mgr.items)
        for key in self.ids:
            r = mgr.items[key]
            m = r["manifest"]
            state = "运行中" if key in mgr.active else "已暂停" if r["enabled"] else "已停用"
            caption = f"{state}    {m['name']}   v{m['version']}"
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.AccessibleTextRole, caption)
            item.setSizeHint(QSize(0, 50))
            self.list.addItem(item)
            row = QWidget()
            row.setStyleSheet("background:transparent;")
            content = QHBoxLayout(row)
            content.setContentsMargins(12, 0, 12, 0)
            label = QLabel(caption)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            content.addWidget(label, 1)
            switch = SettingSwitch("", row, "")
            switch.setAccessibleName(f"启用插件 {m['name']}")
            switch.setChecked(r["enabled"])
            switch.setEnabled(not mgr.safe or r["enabled"])
            switch.clicked.connect(
                lambda enabled, plugin_id=key, control=switch: self.set_enabled(plugin_id, control, enabled))
            content.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
            self.list.setItemWidget(item, row)
        self.list.setCurrentRow(self.ids.index(pid) if pid in self.ids else 0)
        self.select(self.list.currentRow())

    def select(self, index):
        if index < 0:
            self.info.setText("导入 ZIP 后手动启用。更新时重新导入同一插件的新版本。（该功能测试中）")
            return
        item = self.manager.items[self.ids[index]]
        m = item["manifest"]
        self.info.setText(f"{m['description']}\n\n作者：{m['author']}")

    def set_enabled(self, pid, switch, enabled):
        if self.manager.items[pid]["enabled"] == enabled:
            return
        self.list.setCurrentRow(self.ids.index(pid))
        self.run("toggle")
        switch.setChecked(self.manager.items[pid]["enabled"])

    def plugin_menu(self, point):
        item = self.list.itemAt(point)
        if item is None:
            return
        self.list.setCurrentItem(item)
        record = self.manager.items[self.ids[self.list.row(item)]]
        menu = QMenu(self)
        menu.setStyleSheet("QMenu::item { padding: 4px 32px 4px 20px; }")
        if not record["manifest"].get("feature"):
            menu.addAction("调整位置", lambda: self.run("slot"))
        menu.addAction("删除插件", lambda: self.run("delete"))
        menu.exec(self.list.viewport().mapToGlobal(point))
        menu.deleteLater()

    def run(self, action):
        mgr = self.manager
        payload = None
        try:
            if action == "import":
                path, _ = QFileDialog.getOpenFileName(self, "导入插件", "", "插件 (*.zip)")
                if not path:
                    return
                m, payload = read_package(Path(path), include_code=True)
                pid = m["id"]
                old = mgr.items.get(pid)
                title = "安装插件"
                if old:
                    prev = old["manifest"]
                    require(m["author"] == prev["author"], "同一 ID 的作者不同，无法覆盖")
                    repair = bool(payload and m["version"] == prev["version"])
                    require(repair or version(m["version"]) > version(prev["version"]), "请导入更高版本")
                    title = "重新安装插件" if repair else "更新插件 v" + prev["version"] + " → v" + m["version"]
                msg = (f"插件：{m['name']} v{m['version']}\n作者：{m['author']}（未验证）\nID：{pid}\n"
                       f"权限：{', '.join(m['permissions'])}\n仅安装来自可信来源的插件。是否继续？")
                if QMessageBox.question(self, title, msg) != QMessageBox.StandardButton.Yes:
                    return
                if m.get("feature") == "local_music" and m["version"] in ("1.1.1", "1.1.2"):
                    install_weather(Path(path), self.manager.root.parent)
                record = dict(manifest=m, enabled=bool(old and old["enabled"]),
                              slot=old["slot"] if old else m["slot"])
            else:
                pid = self.ids[self.list.currentRow()]
                record = self.manager.items[pid].copy()
                if action == "delete":
                    if QMessageBox.question(self, "删除插件", f"删除「{record['manifest']['name']}」及其文件夹？保存在插件文件夹里的数据也会删除。") != QMessageBox.StandardButton.Yes:
                        return
                    record = None
                elif action == "slot":
                    slots = list(SLOTS)
                    choice, ok = QInputDialog.getItem(self, "调整位置", "主屏位置", list(SLOTS.values()),
                                                      slots.index(record["slot"]), False)
                    if not ok:
                        return
                    record["slot"] = slots[list(SLOTS.values()).index(choice)]
                else:
                    record["enabled"] = not record["enabled"]
            mgr.change(pid, record, payload=payload)
            self.populate(pid)
        except Exception as exc:
            diag.event("插件操作失败", type(exc).__name__)
            QMessageBox.warning(self, "插件操作失败", str(exc)[:250])

