from collections import Counter, deque
from datetime import datetime
from PySide6.QtCore import Qt
import hashlib, json, platform, shutil, sys, re
from pathlib import Path
from PySide6.QtCore import QUrl, qVersion
from PySide6.QtGui import QGuiApplication, QImageReader
from PySide6.QtWebEngineCore import QWebEngineSettings

VERSION = "v1.5.2"
ROOT = Path(__file__).resolve().parent


def build_id():
    digest = hashlib.sha256()
    bundled = [ROOT / name for name in EXPECTED if name.startswith("plugins/")]
    files = [*ROOT.glob("*.py"), ROOT / "stage.html", ROOT / "portrait.js", ROOT / "launch.bat", *bundled]
    for name in sorted(files):
        try:
            digest.update(name.relative_to(ROOT).as_posix().encode())
            digest.update(name.read_bytes().replace(b"\r\n", b"\n"))
        except OSError:
            return "文件读取失败"
    return digest.hexdigest()[:12]

BASE = ROOT / 'assets/characters/l2d'
EXPECTED = {'desk_plugins.py': '6804c4cfd1612532eb175163977a7b1a1ec401971a3824c729240886522be7b4', 'audio_settings.py': '455865dc13450276a837419fbf4fede31922288e2d82e07cd67411d77b68ab61', 'desk.py': '436c5eec991cc4d9e7a4aa9694f8c0287a08e538defab29778b4608717a721fe', 'portrait.js': '30f2e18a5f9d7a483cd447102d5d859de56085823039e2203e48bc8092b080a1', 'stage.html': 'b3c10180e325891bcb4b605d610c547b2029cfc942349e90a6cf71134ef06327', 'assets/characters/l2d/cubism/core.js': '25ae938cb4fe282ce189b357bcc97e603d1e1f7ec78bf04150d401c23cdc792f', 'assets/characters/l2d/cubism/pixi.js': '403f2f2ee8145fa17f60c5c89403056efe2680e5096ec2762036486914ed19c5', 'assets/characters/l2d/cubism/display.js': 'af1267e6d52759b245766c578d905bfa025b532d5c3cc727c370957c4409e21b', 'assets/characters/l2d/spine-player.js': 'b0aa6b7c1abbb82844ce3485c6362acc0e1b6eed815ec05825e83cb183b4cb28', 'library.py': 'ba9822a275f79b9cb6361278ef2af266d58fb614b64135ca04919747fb245525', 'uttu.py': '1af59e809e5f69f4ac0c0cf29c98a8e3fcbf0a96cb4c4e77e1843ecd9f351b67', 'plugins/deskpaper-music/code/audio_loop.py': 'b87403abf799491bcfb0c2d0333db1a001087f3a65290e2064d9eec6900bf86d', 'plugins/deskpaper-music/code/audio_pack.py': '589412316f51a32700f33145d63eccfe9a6ce42433a436d4ea0b0cf43dca92f1', 'plugins/deskpaper-music/code/catalog.py': 'a547b3dd19023e7f7671911e9fb2ab50ad429649cb3797f6aca2d2cedd99691b', 'plugins/deskpaper-music/code/ost_catalog.json': '5b659e92e188954eb179b3f5fcfdf807bf24dbab5980253e1fcf53daaab46f5a', 'plugins/deskpaper-music/code/ost_local_mapping.json': 'dd4c2cc687784a49f58091714f36d03ee3d3a2300949c218f7cd558de5b6bad0', 'plugins/deskpaper-music/code/player.py': '23f3fd9dc58e83b063a2422b97b76b52b2d35ffbd1d41da2a714d5fc45a8cf4c', 'plugins/deskpaper-music/code/__init__.py': 'acb43f27b08ed48f904717330c4d7b1a52906debf93234cea469a38483c90ae4'}

def plugin_digest(name, version):
    # v1.1.2 changed only player.py. Keep the previous release pinned separately.
    if name == "plugins/deskpaper-music/code/player.py" and version in ("1.1.0", "1.1.1"):
        return "c7b5f7828358ec128bdb11bfd355ce338fe1132e1501fa4551823b12703dc562"
    return EXPECTED[name]


def check_file(path, digest=None):
    try:
        n = path.stat().st_size
        if not n: return '异常：空文件'
        with path.open('rb') as stream:
            head = stream.read(32)
        if not head: return '异常：不可读'
        if digest and hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            return f'{n} B，与参考版不同（可能已更新或损坏）'
        if path.suffix.lower() in ('.webp','.png','.jpg','.jpeg','.bmp'):
            size = QImageReader(str(path)).size()
            return f'{n} B | {size.width()}×{size.height()}' if size.isValid() else '图像头无法识别'
        if path.suffix=='.moc3' and not head.startswith(b'MOC3'): return '异常：MOC3 文件头不匹配'
        return f'{n} B'+(' | SHA256 一致' if digest else ' | 可读取文件头')
    except FileNotFoundError: return '缺失'
    except OSError as e: return '无法读取 '+type(e).__name__

history = deque(maxlen=60)
counts = Counter()


def event(label, detail=""):
    counts[label] += 1
    history.append(f"{datetime.now():%H:%M:%S.%f}"[:-3] + f"  {label} {detail}".rstrip())


def failed(label, error):
    text = str(error)
    code = re.search(r"(?:HTTP Error |WinError |Errno )\d+", text)
    reason = code.group() if code else next(
        (word for word in ("timeout", "timed out", "SSL", "DNS", "404", "403", "连接中断",
                           "空间不足", "权限", "无法读取", "下载不完整") if word.casefold() in text.casefold()),
        type(error).__name__ if isinstance(error, Exception) else "未分类错误")
    event(label, reason)


def format_report(lines, observations):
    header, details, issues = [], [], []
    section = ""
    logs = False
    for line in lines:
        if not line:
            continue
        if line.startswith("【") and line.endswith("】"):
            section = line[1:-1]
            logs = logs or section == "页面与互动事件"
            details.extend(["", line])
        elif not section:
            header.append(line)
        else:
            details.append(line)
            if logs:
                continue
            if any(flag in line for flag in ("异常：", "警告", "未完成", "检测中断", "未收到",
                                             "配置读取失败", "文件缺失", "采集错误 True",
                                             "WebGL 丢失 True", "图像头无法识别")):
                issues.append(f"· {section} / {line}")
    if not issues:
        issues.append("本次自动检测未标出异常或警告，实际画面和声音请参照用户确认。")
    return [*header, "", "【异常与警告摘要】", *issues, "", "【用户确认】", *observations, *details]


def inventory(desk):
    state = desk.state
    lines = ["【剪贴簿与配置】"]
    for category in ("main_story", "character_story", "illustrations", "backgrounds"):
        folder = desk.backgrounds / category
        files = list(folder.glob("*/*.webp"))
        empty = sum(1 for path in files if not path.stat().st_size)
        lines.append(f"{category} | {len(files)} 张 | 空文件 {empty}" +
                     (" | 未创建目录" if not folder.is_dir() else ""))
    imports = state.get("library", [])
    lines.append(f"导入记录 {len(imports)} | 路径失效 {sum(not Path(f).is_file() for f in imports)}")
    try:
        saved = json.loads(desk.state_file.read_text(encoding="utf8"))
        keys = ("wallpaper", "wallpaper_layouts", "show_wallpaper", "framing")
        fields = [p+k for p in ("", "second_") for k in keys] + ["character_topmost", "character_hidden", "model", "character"]
        mismatch = [k for k in fields if saved.get(k) != state.get(k) and
                    not (saved.get(k) is None and state.get(k) == {})]
        lines.append("磁盘与当前配置差异：" + ("、".join(mismatch) or "无"))
    except (OSError, ValueError, AttributeError) as error:
        lines.append("配置读取失败：" + type(error).__name__)
    lines.append("【人物资源与下载完整性】")
    records = state.get("characters", {})
    incomplete = [slug for slug, record in records.items() if record.get("bundle", {}).get("complete") is False]
    lines.append(f"本地人物 {len(records)} | 上次下载标记不完整 {len(incomplete)} " + " ".join(incomplete[:10]))
    selected = records.get(state.get("character"), {})
    bundle = selected.get("bundle", {})
    if bundle:
        lines.append(f"当前人物上次登记：造型 {len(selected.get('variants', []))} | 英语语音 {bundle.get('voices')} | "
                     f"失败项 {len(bundle.get('failed', []))} | 缺文件 {bundle.get('missing_files', 0)}")
    for stem, warnings in bundle.get("interaction_compatibility", {}).items():
        lines.append(f"造型 {stem} 口型与表情文件检查：" + ("；".join(warnings) if warnings else "未发现异常"))
    lines.append("【有声书跟随与口型】")
    follow = desk.audio_follow
    stem = desk.current_stem()
    lines.append(f"有声书：启用 {follow.config.get('enabled')} | 监听活动 {follow.active} | 峰值 {follow.level:.3f} | "
                 f"采集错误 {bool(follow.error)} | 口型 {follow.config['mouths'].get(stem) or '默认'} | "
                 f"表情 {follow.config['expressions'].get(stem) or '默认'}")
    return lines


def display_report(desk, samples):
    lines = ["【桌面菜单与虚拟桌面】"]
    add = lines.append
    def timer(name):
        obj = getattr(desk, name, None)
        return f"{obj.interval()} ms" if obj and obj.isActive() else "未运行"
    add(f"菜单可见 {desk.menu.isVisible()} | 长按隐藏 {desk.menu_hidden_by_hold} | "
        f"展开 {not desk.actions[0].isHidden()} | 抽屉 {desk.drawer.isVisible()} | "
        f"坐标 {desk.menu.x()},{desk.menu.y()} | 层级检查 {timer('menu_layer_timer')}")
    add(f"桌面切换监测 {timer('host_timer')} | 虚拟桌面标识可读 {bool(getattr(desk,'desktop_id',None))} | "
        f"系统壁纸刷新 {timer('system_timer')}")
    if desk.attached and not desk.menu_hidden_by_hold and not desk.menu.isVisible():
        add("警告：未长按隐藏，但菜单不可见")
    state = desk.state
    pin = state.get("character_topmost", False)
    add(f"置顶开关 {pin} | 隐藏人物 {state.get('character_hidden', False)}")
    if desk.attached and len(QGuiApplication.screens()) > 1 and not desk.second:
        add("警告：系统已识别多屏，副屏窗口尚未创建")
    for window, prefix, title in ((desk, "", "主屏"), (desk.second, "second_", "副屏")):
        if not window:
            continue
        add(f"【{title} · 壁纸与人物】")
        scene = getattr(window, "last_scene", {})
        screen = window.desktop_screen
        if screen not in QGuiApplication.screens():
            add("异常：屏幕已断开")
            continue
        area = screen.geometry()
        add(f"挂载标记 {window.attached} | 窗口可见 {window.isVisible()} | "
            f"窗口 {window.width()}×{window.height()} | 屏幕 {area.width()}×{area.height()} | "
            f"底部预留 {scene.get('bottomInset')} | 点击轮询 {window.click_input.timer.isActive() if hasattr(window,'click_input') else False}")
        if getattr(window, "problem", ""):
            add("副屏状态：" + window.problem)
        selected = Path(state.get(prefix+"wallpaper") or desk.default_wallpaper)
        path = Path(QUrl(scene.get("wallpaper", "")).toLocalFile())
        layouts = state.get(prefix+"wallpaper_layouts", {})
        layout = scene.get("wallpaperLayout", {})
        add(f"应用壁纸开关 {state.get(prefix+'show_wallpaper',True)} | 选图存在 {selected.is_file()} | "
            f"实际下发 {path.name if path.is_relative_to(ROOT) else '外部图片'} | "
            f"与选图一致 {selected == path} | 已保存布局 {len(layouts)}")
        add(f"壁纸构图：缩放 {layout.get('zoom',100)}% | 横向 {layout.get('x',50):.1f}% | 纵向 {layout.get('y',50):.1f}%")
        if scene.get("hideWallpaper"):
            add("系统背景来源：" + ("Windows 图片" if scene.get("systemBackground",{}).get("url") else "桌面底色"))
        add("人物构图：" + str(scene.get("framing") or "默认"))
        overlay = getattr(window, "character_overlay", None)
        active = bool(overlay and overlay.active)
        if pin and scene.get("model") and not active:
            add("警告：已请求置顶，置顶层尚未接管")
        if overlay:
            if active and (not overlay.isVisible() or overlay.windowOpacity() < 0.99):
                add("警告：置顶层已接管，但窗口隐藏或透明度过低")
            flags = overlay.windowFlags()
            add(f"置顶层：页面就绪 {overlay.ready} | 已接管 {active} | 可见 {overlay.isVisible()} | "
                f"不透明度 {overlay.windowOpacity():.2f} | 覆盖目标屏 {overlay.geometry()==area} | "
                f"置顶标记 {bool(flags & Qt.WindowType.WindowStaysOnTopHint)} | "
                f"鼠标穿透 {bool(flags & Qt.WindowType.WindowTransparentForInput)}")
        for layer, view in (("桌面层",window.stage), ("置顶层",overlay.view if overlay else None)):
            if view is None:
                continue
            add(f"【{title} · {layer}渲染】")
            key = title+layer
            page = view.page()
            add(f"{layer}：可见 {page.isVisible()} | 加载中 {page.isLoading()} | 进程存在 {page.renderProcessPid()>0} | 静音 {page.isAudioMuted()}")
            pair = samples.get(key, {})
            current = pair.get(1)
            if not current:
                add("异常：未收到页面采样，可能正在加载或渲染无响应")
                continue
            add(f"页面 {current['viewport']} | 图片 {current['image']} | 画布 {current['canvas']} | "
                f"背景透明 {current['transparent']} | 页面隐藏 {current['hidden']}")
            if layer == "桌面层":
                if current["off"] != bool(scene.get("hideWallpaper")):
                    add("异常：壁纸开关与页面实际状态不同")
                if not current["off"]:
                    add(f"图片区域 {current['rect']} | 铺满 {current['cover']} | 实际布局 {current['layout']}")
                    if not current["cover"] or not current["decoded"]:
                        add("警告：壁纸尚未解码或未铺满屏幕")
                    if not current["matches"]:
                        add("警告：页面图片与下发地址不同，检查默认图回退")
            elif not current["transparent"] or not current["off"]:
                add("异常：置顶层仍有背景，可能遮挡其他窗口")
            expected = bool(scene.get("model")) and (active == (layer == "置顶层"))
            add(f"模型 {current['model']} | 首帧标记 {current['painted']} | WebGL 丢失 {current['lost']} | 音频 {current['audio']}")
            if expected and not current["painted"]:
                add("警告：预期显示人物，尚未收到该造型的首帧标记")
            if not expected and current["painted"]:
                add("警告：非目标层仍有模型，检查置顶交接")
            if 0 in pair:
                elapsed = current["time"] - pair[0]["time"]
                frames = current["frames"] - pair[0]["frames"]
                add(f"模型帧采样 {frames} 次 / {elapsed} ms")
                previous = pair[0]
                before, after = previous.get("modelClockMs"), current.get("modelClockMs")
                if (expected and not current.get("paused") and not previous.get("paused")
                        and elapsed > 0 and current.get("modelRequest") == previous.get("modelRequest")
                        and current.get("motion") == previous.get("motion")
                        and isinstance(before, (int, float)) and isinstance(after, (int, float))
                        and after >= before):
                    rate = (after - before) / elapsed
                    add(f"动画时钟：{rate:.2f}× | 动作：{current.get('motion') or '未识别'}")
                    if rate > 1.12:
                        add("警告：动画时钟比实际经过的时间快")
                if current.get("paused"):
                    add("人物按显示规则暂停：" + current["mode"])
                elif expected and frames <= 0 and elapsed > 0:
                    add("警告：目标层未更新模型帧")
            else:
                add("首次采样缺失，帧率未验证")
            lines.extend(current["errors"][-3:])
    return lines


def collect(desk,scene,stem,sample):
    out=['','【运行环境】']
    add=out.append
    def section(title,fn):
        add('【'+title+'】')
        try: fn()
        except Exception as e: add('该项未完成 '+type(e).__name__)
    def env():
        add(f'Python {platform.python_version()} | {sys.maxsize.bit_length()+1} 位 | Qt {qVersion()} | {platform.machine()}')
        add('Python 来源 '+('项目 .venv' if Path(sys.executable).is_relative_to(ROOT/'.venv') else '其他环境'))
        add(f'工作目录与项目一致 {Path.cwd()==ROOT} | 项目路径长度 {len(str(ROOT))} | 剩余空间 {shutil.disk_usage(ROOT).free/2**30:.2f} GiB')
        flags=__import__('os').environ.get('QTWEBENGINE_CHROMIUM_FLAGS','').split()
        add('图形参数 '+(' '.join(x for x in flags if x.startswith(('--use-angle=','--use-gl=','--disable-gpu','--disable-webgl','--enable-unsafe-swiftshader','--disable-software-rasterizer'))) or '未指定'))
    def desktop():
        for i,screen in enumerate(QGuiApplication.screens(),1):
            g=screen.geometry()
            add(f'屏幕 {i} '+('当前' if screen==desk.desktop_screen else '')+f' {g.width()}×{g.height()} @({g.x()},{g.y()}) | DPR {screen.devicePixelRatio()} | {screen.refreshRate():.1f} Hz')
        view=desk.stage
        page=view.page()
        add(f'控件可见 {view.isVisible()} | 页面可见 {page.isVisible()} | 加载中 {page.isLoading()} | 缩放 {page.zoomFactor()} | 页面静音 {page.isAudioMuted()}')
        add(f'渲染进程存在 {page.renderProcessPid()>0} | 生命周期 {page.lifecycleState().name} | 本地页面 {page.url().isLocalFile()}')
        for name in ('JavascriptEnabled','WebGLEnabled','Accelerated2dCanvasEnabled','LocalContentCanAccessFileUrls','PlaybackRequiresUserGesture'):
            add(name+' '+str(page.settings().testAttribute(getattr(QWebEngineSettings.WebAttribute,name))))
    def files():
        for name,digest in EXPECTED.items():
            if name.startswith("plugins/"):
                plugin_id = Path(name).parts[1]
                record = desk.plugins.items.get(plugin_id)
                if not record:
                    continue
                digest = plugin_digest(name, record["manifest"]["version"])
            add(name+' | '+check_file(ROOT/name,digest))
    def assets():
        for k,v in getattr(desk,'wallpaper_diagnostic',{}).items():
            if v: add(('选中壁纸' if k=='selected' else '默认壁纸')+' | '+check_file(Path(v)))
        add('语音样本 | '+(check_file(Path(QUrl(sample).toLocalFile())) if sample else '无'))
        add('隐藏角色 '+str(scene.get('characterHidden'))+' | 位置缩放 '+str(scene.get('framing',{}))[:120])
        if not scene.get('model'):
            if stem and not scene.get('characterHidden'):
                for d in ['cubism','spine','models']:
                    add(f'{d}/{stem} 目录存在 '+str((BASE/d/str(stem)).is_dir()))
            return
        p=Path(QUrl(scene['model']).toLocalFile())
        add(str(p.relative_to(ROOT))+' | '+check_file(p))
        def ref(label,name):
            f=(p.parent/name).resolve()
            if not f.is_relative_to(ROOT): add(label+' 项目外引用，跳过')
            else: add(label+' '+f.name+' | '+check_file(f))
        if p.suffix=='.skel':
            atlas=p.with_suffix('.atlas')
            ref('图集',atlas.name)
            for block in re.split(r'\n[ \t]*\n',atlas.read_text('utf-8-sig').strip())[:64]:
                ref('贴图',block.splitlines()[0].strip())
        else:
            f=json.loads(p.read_text('utf-8-sig'))['FileReferences']
            for k in ['Moc','Physics','Pose','UserData']:
                if k in f: ref(k,f[k])
                elif k=='Moc': add('异常：缺少 Moc 引用')
            for t in f.get('Textures',[])[:64]: ref('贴图',t)
            motions=f.get('Motions',{})
            add(f"贴图 {len(f.get('Textures',[]))} | 动作组 {len(motions)} | Idle {len(motions.get('Idle',[]))} | 表情 {len(f.get('Expressions',[]))}")
            for m in motions.get('Idle',[])[:20]: ref('待机',m['File'])
    try: env()
    except Exception as e: add(type(e).__name__)
    try:
        out.extend(inventory(desk))
    except Exception as error:
        add("【资源与配置】")
        add("该项未完成 " + type(error).__name__)
    section('显示与 Qt WebEngine',desktop)
    section('安装文件 · 运行库以开发机版本为参考',files)
    section('壁纸、语音与模型文件校验',assets)
    return out
