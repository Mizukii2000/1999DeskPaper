"""Controls for choosing which desktop interactions can play."""
import json
import re

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QScrollArea, QStackedWidget, QTabBar, QVBoxLayout, QWidget,
)

import uttu
import voice
from library import PanelCombo, PanelDialog, submit


EXPRESSION_NAMES = {
    "biyan": "闭眼", "biyanxiao": "闭眼笑", "chaofeng": "嘲讽", "chensi": "沉思",
    "chijing": "吃惊", "deyi": "得意", "diluo": "低落", "gaoao": "高傲",
    "idle": "默认表情", "jingjie": "警戒", "jingya": "惊讶", "shiluo": "失落",
    "kaixin": "开心", "lengmo": "冷漠", "lianhong": "脸红", "moai": "默哀",
    "nanguo": "难过", "pingjing": "平静", "renzhen": "认真", "sashuang": "飒爽",
    "shengqi": "生气", "sisuo": "思索", "weixiao": "微笑", "xiyue": "喜悦",
    "yansu": "严肃", "yihuo": "疑惑", "zhaoji": "着急",
}
ACTION_NAMES = {
    **EXPRESSION_NAMES,
    "bizui": "闭嘴", "chayao": "叉腰", "taishou": "抬手", "waitou": "歪头", "yanjing": "眼睛",
    "baoxiong": "抱胸", "beishou": "背手", "chizi": "持尺", "chuihao": "吹号",
    "cidao": "刺刀", "diantou": "点头", "duijing": "对镜", "emo": "恶魔",
    "fangmu": "放牧", "feihua": "飞花", "fuxiong": "抚胸", "gaoju": "高举",
    "gezi": "鸽子", "hezhang": "合掌", "huabi": "画笔", "huijian": "挥剑",
    "idle": "待机", "jingji": "荆棘", "kanshou": "看手",
    "lashuan": "拉栓", "liaofa": "撩发", "limao": "礼帽", "liuxing": "流星",
    "mangmu": "盲目", "pifeng": "披风", "qidao": "祈祷", "shenshou": "伸手",
    "shifang": "释放", "shiyan": "誓言", "shizhi": "食指", "shoujia": "收架",
    "sikao": "思考", "tianping": "天平", "toufa": "头发", "toukui": "偷窥",
    "woquan": "握拳", "xingkong": "星空", "xingli": "行礼", "yaoqing": "邀请",
    "yaoshi": "钥匙", "yaotou": "摇头", "zhaoliang": "照亮", "zhengli": "整理",
    "zhiren": "指人", "zuohua": "作画", "biandui": "编队", "biaoyang": "表扬",
    "fangzhi": "放置", "huode": "获得", "jineng": "技能", "qinmiwanshang": "亲密·晚上",
    "shiyi": "示意", "tiaoxin": "挑衅", "loop": "循环", "start": "开始", "end": "结束",
    "chaos": "混乱",
}


def resource_title(name, glossary):
    stem = name.removesuffix(".motion3.json").removesuffix(".exp3.json")
    key = re.sub(r"^[betm]_", "", stem)
    parts = []
    for piece in key.split("_"):
        match = re.fullmatch(r"([a-z]+)([0-9]*)", piece)
        if match and match[1] in glossary:
            parts.append(glossary[match[1]] + (f" {match[2]}" if match[2] else ""))
        else:
            parts.append(piece)
    return " · ".join(parts) if any(part not in key.split("_") for part in parts) else key


class InteractionPanel(PanelDialog):
    @classmethod
    def open_for(cls, desk):
        from desk import CHARACTERS, MODELS

        stem = desk.current_stem()
        slug = desk.state.get("character", "marsha")
        if not stem:
            QMessageBox.information(desk.menu, "人物编辑设置", "请先选择一个角色造型。")
            return
        record = desk.state.get("characters", {}).get(slug, {})
        names = {ident: uttu.variant_title(name, ident) for name, ident in record.get("variants", ())}
        if slug == "marsha":
            names.update({ident: name for name, (_, ident) in MODELS.items()})
        character = record.get("title") or record.get("name") or ("玛尔莎" if slug == "marsha" else "当前角色")
        dialog = cls(desk, slug, stem, names, character, CHARACTERS, record.get("voice_language", "en"))
        dialog.exec()
        dialog.deleteLater()

    def __init__(self, desk, slug, stem, names, character, assets, language):
        outfit = names.get(stem, "当前造型")
        super().__init__(desk, f"人物编辑设置 · {character} · {outfit}", resizable=True)
        self.desk, self.slug, self.stem = desk, slug, stem
        self.names = names
        self.filters = desk.state.get("interaction_filters", {})
        self.old_actions = self.filters.get("actions", {}).get(stem, [])
        self.old_voice = self.filters.get("voice_outfits", {}).get(stem, [])
        self.voices = voice.voice_inventory(slug, assets, assets, allow_download=False, language=language)
        self.action_checks = {}
        self.expression_checks = {}
        from audio_settings import expression_options
        self.expression_items = {
            name: entry for name, entry in expression_options(stem, str(assets)).items()
            if name.casefold().removeprefix("e_") not in {"idle", "default"}
        }
        saved_expressions = self.filters.get("expressions", {}).get(stem, [])
        self.old_expressions = sorted({
            next((name for name in voice.facial_expression_names(stem, key) if name in self.expression_items), key)
            for key in saved_expressions
        })
        self.assets = assets
        self.voice_checks = {}
        self.action_names = {}
        self.paired_actions = {}
        self.closed = False

        area = (QApplication.screenAt(QCursor.pos()) or desk.screen()).availableGeometry()
        self.height_limit = max(300, area.height() - 32)
        self.resize(min(620, area.width() - 28), min(660, self.height_limit))
        mode = PanelCombo()
        mode.addItems(["动作", "语音", "表情"])
        mode.setMinimumWidth(105)
        mode.setStyleSheet(mode.styleSheet() + """
            QComboBox { background:#262320; color:#f4ead9; border:0; border-radius:0;
                border-bottom:2px solid #df6931; padding:6px 24px 6px 12px; }
            QComboBox:hover { background:#312a24; }
        """)
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.addStretch()
        mode_row.addWidget(mode)
        self.mode = mode
        self.body.addLayout(mode_row)
        tab_divider = QWidget()
        tab_divider.setFixedHeight(1)
        tab_divider.setStyleSheet("background:#493629;")
        self.body.addWidget(tab_divider)

        self.pages = QStackedWidget()
        self.action_page = self.make_scroll()
        action_page = QWidget()
        self.action_toolbar = QHBoxLayout(action_page)
        self.action_toolbar.setContentsMargins(0, 0, 0, 0)
        self.action_toolbar.setSpacing(10)
        self.action_toolbar.addWidget(self.action_page, 1)
        self.pages.addWidget(action_page)
        voice_page = QWidget()
        voice_layout = QVBoxLayout(voice_page)
        voice_layout.setContentsMargins(0, 0, 0, 0)
        voice_layout.setSpacing(5)
        self.outfits = QTabBar()
        self.outfits.setStyleSheet("""
            QTabBar::tab { color:#c7b9a9; background:transparent; padding:5px 10px;
                margin:5px 6px 0 0; border:0; border-radius:4px; }
            QTabBar::tab:hover { background:#34312a; }
            QTabBar::tab:selected { color:#f4ead9; background:#4b574f; }
        """)
        self.outfits.setUsesScrollButtons(True)
        self.outfits.setExpanding(False)
        mode_row.insertWidget(0, self.outfits, 1)
        self.action_outfit_label = QTabBar()
        self.action_outfit_label.setStyleSheet(self.outfits.styleSheet())
        self.action_outfit_label.setExpanding(False)
        self.action_outfit_label.addTab(names.get(stem, "当前造型"))
        mode_row.insertWidget(0, self.action_outfit_label, 1)
        self.voice_page = self.make_scroll()
        voice_layout.addWidget(self.voice_page, 1)
        self.pages.addWidget(voice_page)
        self.expression_page = self.make_scroll()
        self.pages.addWidget(self.expression_page)
        self.fill_expressions()
        self.body.addWidget(self.pages, 1)

        footer = QHBoxLayout()
        self.status = QLabel()
        self.status.setStyleSheet("color:#b9aa97;")
        footer.addWidget(self.status, 1)
        self.apply_all = QPushButton("应用到全部")
        self.apply_all.clicked.connect(lambda: self.save_filters(apply_all=self.pages.currentIndex()))
        footer.addWidget(self.apply_all)
        save = QPushButton("保存")
        save.clicked.connect(lambda: self.save_filters())
        footer.addWidget(save)
        self.body.addLayout(footer)
        mode.currentIndexChanged.connect(self.switch_page)
        self.switch_page(0)

        if slug == "voyager":
            self.action_names.update((path.name, path) for path in uttu.voyager_dialogue_files(stem, assets))
            folder = assets / "l2d" / "interactions" / stem / "motions"
            for path, transcript, _ in self.voices:
                if not voice.voyager_instrumental(transcript):
                    continue
                motion = desk.voyager_pair_for(stem, path.name).get("motion", "")
                if uttu.VOYAGER_BODY_ACTION.fullmatch(motion) and (folder / motion).is_file():
                    self.action_names[motion] = folder / motion
                    self.paired_actions[path.name] = motion
        else:
            self.action_names.update(uttu.cached_interaction_motions(stem, assets, assets))
        self.fill_actions(self.old_actions)
        self.apply_all.setEnabled(bool(self.action_names))
        self.load_spine_names()

        outfits = {outfit for _, _, outfit in self.voices}
        outfits.add("")
        for outfit in sorted(outfits, key=lambda name: (bool(name), name != stem, names.get(name, name))):
            label = names.get(outfit, "造型专属") if outfit else "默认"
            self.outfits.setTabData(self.outfits.addTab(label), outfit)
        self.outfits.setVisible(self.pages.currentIndex() == 1)
        self.voice_draft = set(self.old_voice)
        cache = assets / "voice-category-cache"
        legacy = desk.store / "voice-category-cache"
        self.categories = (voice.cached_voice_categories(slug, legacy)
                           | voice.cached_voice_categories(slug, cache))
        self.fill_voices()
        self.outfits.currentChanged.connect(self.change_outfit)
        if any(path.name not in self.categories for path, _, _ in self.voices):
            submit(lambda: voice.voice_categories(slug, cache), self.categories_loaded)
        self.finished.connect(self.stop_preview)

    @staticmethod
    def make_scroll():
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        return scroll

    @staticmethod
    def check_row(label, enabled, preview=None):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(6, 0, 5, 0)
        layout.setSpacing(8)
        check = QCheckBox(label if preview is None else "")
        check.setAccessibleName(f"启用 {label}")
        check.setChecked(enabled)
        check.setStyleSheet("QCheckBox { color:#f4ead9; min-height:26px; spacing:8px; }")
        layout.addWidget(check, 1 if preview is None else 0)
        if preview is not None:
            listen = QPushButton(label)
            listen.setCursor(Qt.CursorShape.PointingHandCursor)
            listen.setStyleSheet("QPushButton { border:0; background:transparent; text-align:left; padding:3px; }"
                                 "QPushButton:hover { color:#f4aa7d; background:#302721; }")
            listen.clicked.connect(preview)
            layout.addWidget(listen, 1)
        return row, check

    @staticmethod
    def disabled(checks, previous):
        return sorted((set(previous) - checks.keys()) |
                      {key for key, check in checks.items() if not check.isChecked()})

    @staticmethod
    def make_grid():
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return grid

    def fill_actions(self, disabled):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 8, 0)
        grid = self.make_grid()
        layout.addLayout(grid)
        layout.addStretch()
        self.action_checks.clear()
        for index, name in enumerate(sorted(self.action_names)):
            row, check = self.check_row(resource_title(name, ACTION_NAMES), name not in disabled,
                                        lambda _=False, key=name: self.preview_action(key))
            self.action_checks[name] = check
            check.toggled.connect(lambda enabled, key=name: self.action_toggled(key, enabled))
            grid.addWidget(row, index // 2, index % 2)
        if not self.action_names:
            layout.insertWidget(0, QLabel("当前造型暂无可用动作。"))
        self.action_page.setWidget(widget)
        if self.pages.currentIndex() == 0:
            QTimer.singleShot(0, self, self.fit_page_height)

    def add_spine(self, names):
        if self.closed or not isinstance(names, list) or not names:
            return
        disabled = self.disabled(self.action_checks, self.old_actions)
        self.action_names.update((name, None) for name in names if isinstance(name, str))
        self.fill_actions(disabled)
        if self.pages.currentIndex() == 0:
            self.apply_all.setEnabled(bool(self.action_names))

    def fill_voices(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(5)
        self.voice_checks.clear()
        outfit = self.outfits.tabData(self.outfits.currentIndex()) if self.outfits.count() else ""
        groups = {"normal": [], "battle": [], "outfit": [], "unknown": []}
        for index, (path, text, variant) in enumerate(self.voices, 1):
            if variant != outfit:
                continue
            group, title = self.categories.get(path.name, ("unknown", ""))
            groups["outfit" if variant else group if group in groups else "unknown"].append(
                (path, text, title or f"语音 {index:02d}"))
        titles = {"normal": "普通语音", "battle": "战斗语音",
                  "outfit": "造型专属语音", "unknown": "待分类"}
        added = False
        for group, rows in groups.items():
            if not rows:
                continue
            if added:
                divider = QWidget()
                divider.setFixedHeight(1)
                divider.setStyleSheet("background:#493629;")
                layout.addSpacing(3)
                layout.addWidget(divider)
                layout.addSpacing(2)
            heading_top = 4 if added else 1
            added = True
            heading = QLabel(titles[group])
            heading.setStyleSheet("color:#df9b68; font-weight:600;")
            toggle = QPushButton()
            toggle.setMinimumSize(86, 32)
            toggle.setStyleSheet("QPushButton { padding:3px 10px; }")
            category_bar = QHBoxLayout()
            category_bar.setContentsMargins(6, heading_top, 0, 4)
            category_bar.setSpacing(10)
            category_bar.addWidget(heading, 0, Qt.AlignmentFlag.AlignVCenter)
            category_bar.addWidget(toggle, 0, Qt.AlignmentFlag.AlignVCenter)
            category_bar.addStretch()
            layout.addLayout(category_bar)
            grid = self.make_grid()
            layout.addLayout(grid)
            counts = {}
            category_checks = []
            for index, (path, text, title) in enumerate(rows):
                counts[title] = counts.get(title, 0) + 1
                label = title if counts[title] == 1 else f"{title}（{counts[title]}）"
                row, check = self.check_row(label, path.name not in self.voice_draft,
                    lambda _=False, p=path, t=text, name=label: self.preview_voice(p, t, name))
                self.voice_checks[path.name] = check
                check.toggled.connect(lambda enabled, key=path.name: self.voice_toggled(key, enabled))
                category_checks.append(check)
                grid.addWidget(row, index // 2, index % 2)

            def update_toggle(_checked=False, checks=category_checks, button=toggle):
                button.setText("取消全选" if all(check.isChecked() for check in checks) else "全选")

            def toggle_category(_checked=False, checks=category_checks):
                enabled = not all(check.isChecked() for check in checks)
                for check in checks:
                    check.setChecked(enabled)

            toggle.clicked.connect(toggle_category)
            for check in category_checks:
                check.toggled.connect(update_toggle)
            update_toggle()
        if not added:
            layout.addWidget(QLabel("此造型没有可试听的专属语音。" if outfit else "当前语音资源尚未下载。"))
        layout.addStretch()
        self.voice_page.setWidget(widget)
        if self.pages.currentIndex() == 1:
            QTimer.singleShot(0, self, self.fit_page_height)

    def fill_expressions(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 8, 0)
        grid = self.make_grid()
        for index, (name, (_title, face)) in enumerate(self.expression_items.items()):
            label = resource_title(name, EXPRESSION_NAMES)
            row, check = self.check_row(
                label, name not in self.old_expressions,
                lambda _=False, parameters=face, title=label: self.preview_expression(parameters, title)
            )
            grid.addWidget(row, index // 2, index % 2)
            self.expression_checks[name] = check
        if not self.expression_checks:
            layout.addWidget(QLabel("当前造型没有本地表情文件。"))
        layout.addLayout(grid)
        layout.addStretch()
        self.expression_page.setWidget(widget)

    def fit_page_height(self):
        scroll = (self.action_page, self.voice_page, self.expression_page)[self.pages.currentIndex()]
        content = scroll.widget()
        if self.closed or content is None:
            return
        chrome = self.height() - scroll.viewport().height()
        desired = content.sizeHint().height() + chrome + 8
        minimum = 240
        self.resize(self.width(), min(self.height_limit, max(minimum, desired)))

    def action_toggled(self, motion, enabled):
        if enabled:
            return
        for clip, paired_motion in self.paired_actions.items():
            if paired_motion == motion:
                self.voice_draft.add(clip)
                check = self.voice_checks.get(clip)
                if check is not None:
                    check.setChecked(False)

    def voice_toggled(self, clip, enabled):
        if enabled:
            self.voice_draft.discard(clip)
        else:
            self.voice_draft.add(clip)
        motion = self.paired_actions.get(clip)
        if motion is None:
            return
        check = self.action_checks.get(motion)
        if check is not None:
            check.setChecked(enabled)

    def change_outfit(self, _index):
        self.voice_draft = set(self.disabled(self.voice_checks, self.voice_draft))
        self.fill_voices()

    def categories_loaded(self, categories, _error):
        if not self.closed and categories:
            self.categories.update(categories)
            self.change_outfit(self.outfits.currentIndex())

    def switch_page(self, index):
        self.pages.setCurrentIndex(index)
        self.apply_all.setEnabled(bool((self.action_names, self.voices, self.expression_checks)[index]))
        self.outfits.setVisible(index == 1)
        self.action_outfit_label.setVisible(index != 1)
        QTimer.singleShot(0, self, self.fit_page_height)
        self.status.setText(("勾选启用 · 点击预览", "勾选启用 · 点击试听",
                             "取消勾选后，语音使用默认表情")[index])

    def send_preview(self, kind, payload=None, callback=None):
        primary = next(iter(self.desk.placed_people()), None)
        target = None if self.slug == primary else self.slug
        args = json.dumps([target, kind, payload])
        page = self.desk.character_stage.page()
        script = f"window.routeCharacterPreview?.(...{args})"
        if callback is None:
            page.runJavaScript(script)
        else:
            page.runJavaScript(script, callback)

    def load_spine_names(self):
        def request_finished(result):
            if isinstance(result, list):
                self.add_spine(result)
            elif result:
                poll(result)

        def poll(request_id, attempt=0):
            if self.closed:
                return

            def received(names):
                if isinstance(names, list):
                    self.add_spine(names)
                elif attempt < 15:
                    QTimer.singleShot(40, self, lambda: poll(request_id, attempt + 1))

            self.send_preview("takeNames", request_id, received)

        self.send_preview("names", callback=request_finished)

    def preview_action(self, name):
        path = self.action_names[name]
        url = QUrl.fromLocalFile(str(path)).toString() if path else None
        self.send_preview("action", [name, url])
        self.status.setText(f"预览 · {resource_title(name, ACTION_NAMES)}")

    def preview_expression(self, face, title):
        self.send_preview("expression", face)
        self.status.setText(f"预览 · {title}")

    def preview_voice(self, path, text, title):
        text, english = voice.caption_pair(self.slug, path, text, self.assets)
        sound = {"url": QUrl.fromLocalFile(str(path)).toString(), "text": text, "english": english,
                 "instrumental": self.slug == "voyager" and voice.voyager_instrumental(text)}
        mood = None if sound["instrumental"] else voice.voice_mood(self.slug, text, self.assets)
        disabled = self.disabled(self.expression_checks, self.old_expressions)
        if mood and not voice.facial_expression_disabled(self.stem, mood, disabled, self.expression_items):
            sound["mood"] = mood
            try:
                sound["face"] = voice.facial_expression(self.stem, mood, self.assets, self.assets,
                                                        allow_download=False)
            except (OSError, ValueError):
                pass
        self.send_preview("voice", sound)
        verb = "预览" if self.pages.currentIndex() == 2 else "试听"
        self.status.setText(f"{verb} · {title}")

    def stop_preview(self, _result):
        self.closed = True
        self.send_preview("stop")

    def save_filters(self, *, apply_all=None):
        actions = dict(self.filters.get("actions", {}))
        outfits = dict(self.filters.get("voice_outfits", {}))
        variants = set(self.names) | {self.stem}
        disabled_actions = set(self.disabled(self.action_checks, self.old_actions))
        actions[self.stem] = sorted(disabled_actions)
        if apply_all == 0:
            known_actions = self.action_checks.keys()
            for variant in variants - {self.stem}:
                previous = set(actions.get(variant, []))
                actions[variant] = sorted((previous - known_actions) | (disabled_actions & known_actions))
        if self.voices:
            disabled = set(self.disabled(self.voice_checks, self.voice_draft))
            known = {path.name for path, _, _ in self.voices}
            targets = variants if apply_all == 1 or not variants.intersection(outfits) else {self.stem}
            for variant in targets:
                outfits[variant] = sorted((set(outfits.get(variant, [])) - known) | (disabled & known))
        expressions = dict(self.filters.get("expressions", {}))
        for variant in variants if apply_all == 2 else {self.stem}:
            known = self.expression_checks.keys()
            disabled = set(self.disabled(self.expression_checks, self.old_expressions))
            old = set(expressions.get(variant, []))
            old = {key for key in old
                   if not any(name in known for name in voice.facial_expression_names(variant, key))}
            expressions[variant] = sorted((old - known) | (disabled & known))
        self.desk.state["interaction_filters"] = dict(
            self.filters, actions=actions, voice_outfits=outfits, expressions=expressions
        )
        try:
            self.desk.save_scene()
        except OSError:
            self.desk.state["interaction_filters"] = self.filters
            self.status.setText("保存失败")
            return
        self.accept()

    def reject(self):
        changed = (self.disabled(self.action_checks, self.old_actions) != sorted(self.old_actions)
                   or self.disabled(self.voice_checks, self.voice_draft) != sorted(self.old_voice)
                   or self.disabled(self.expression_checks, self.old_expressions) != sorted(self.old_expressions))
        if not changed:
            super().reject()
            return
        prompt = QMessageBox(self)
        prompt.setWindowTitle("保存修改")
        prompt.setText("要保存人物编辑设置的修改吗？")
        save = prompt.addButton("保存", QMessageBox.ButtonRole.AcceptRole)
        discard = prompt.addButton("不保存", QMessageBox.ButtonRole.DestructiveRole)
        cancel = prompt.addButton("继续编辑", QMessageBox.ButtonRole.RejectRole)
        prompt.setDefaultButton(save)
        prompt.setEscapeButton(cancel)
        prompt.exec()
        if prompt.clickedButton() is save:
            self.save_filters()
        elif prompt.clickedButton() is discard:
            super().reject()
