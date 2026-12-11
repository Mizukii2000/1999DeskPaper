"""Download a complete character library while reusing cached files."""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from pathlib import Path
from tempfile import TemporaryDirectory
import re
from urllib.error import HTTPError

import uttu
import voice

pack_gate = Lock()
pack_locks = {}


def remove_character_assets(slug, stems, assets):
    if slug == "marsha" or not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
        raise ValueError("不能删除此角色")
    l2d = assets / "l2d"
    paths = [assets / "voices" / slug]
    for stem in stems:
        if not isinstance(stem, str) or not stem.isascii() or not stem.isdigit():
            raise ValueError("造型编号无效")
        paths.extend(l2d / group / stem for group in (
            "models", "interactions", "cubism", "spine", "expressions",
            "facial-expressions", "interaction-motions", "talk",
        ))
        paths.append(l2d / "l2d-thumbs" / f"{stem}.webp")
    root = assets.resolve()
    existing = [path for path in paths if path.exists()]
    if any(not path.resolve().is_relative_to(root) for path in existing):
        raise ValueError("素材路径超出人物资源目录")
    with TemporaryDirectory(prefix=".remove-character-", dir=assets) as staging:
        moved = []
        try:
            for index, path in enumerate(existing):
                target = Path(staging) / str(index)
                path.rename(target)
                moved.append((path, target))
        except OSError:
            for path, target in reversed(moved):
                target.rename(path)
            raise


def bundled_variant(stem, assets):
    for suffix, directory in ((".model3.json", "cubism"), (".skel", "spine")):
        path = assets / "l2d" / directory / stem / (stem + suffix)
        if path.is_file():
            return path
    return None


def variant_present(stem, assets):
    """A variant is usable only when its model file ships inside assets."""
    if not stem:
        return False
    for suffix, directory in ((".model3.json", "cubism"), (".skel", "spine"),
                              (".model3.json", "models")):
        if (assets / "l2d" / directory / stem / (stem + suffix)).is_file():
            return True
    return False


def library_complete(record, assets):
    """True when every recorded variant model is present on disk."""
    if not record:
        return False
    stems = record.get("resource_stems") or [stem for _, stem in record.get("variants", ())]
    return bool(stems) and all(variant_present(stem, assets) for stem in stems)


def install_character(slug, cache, assets, report):
    with pack_gate:
        lock = pack_locks.setdefault(slug, Lock())
    with lock:
        return download_character(slug, cache, assets, report)


def download_character(slug, cache, assets, report):
    report("正在读取人物造型目录…")
    variants = uttu.character_models(slug)
    if not variants:
        raise ValueError("UTTU 没有列出可下载的造型")
    ready = []
    failed = []
    unavailable = []
    missing_files = 0

    def install_variant(row):
        title, stem = row
        try:
            model = bundled_variant(stem, assets) or uttu.variant_resource(stem, cache)
        except HTTPError as error:
            return row, False, error.code == 404, False, 0
        except (OSError, ValueError, KeyError, TypeError):
            return row, False, False, False, 0
        failed_files = unavailable_files = 0
        if model.suffix != ".skel":
            try:
                failed_files, unavailable_files = uttu.download_variant_library(stem, cache)
            except (OSError, ValueError, KeyError, TypeError):
                failed_files = 1
        portrait = cache / "l2d" / "l2d-thumbs" / f"{stem}.webp"
        if not (assets / "l2d" / "l2d-thumbs" / portrait.name).is_file():
            try:
                uttu.download(f"{uttu.ART}/headicon_small/{stem}.webp", portrait)
            except OSError:
                # The drawer can fall back to the character's generic portrait.
                pass
        return row, True, False, bool(failed_files), unavailable_files

    with ThreadPoolExecutor(max_workers=min(4, len(variants) + 1)) as workers:
        voice_job = workers.submit(voice.voice_pack, slug, cache, assets)
        jobs = [workers.submit(install_variant, row) for row in variants]
        for index, job in enumerate(jobs, start=1):
            title = variants[index - 1][0]
            report(f"正在准备造型 {index}/{len(variants)} · {title}")
            row, exists, unavailable_model, missing, not_hosted = job.result()
            missing_files += not_hosted
            if exists:
                ready.append(row)
            if unavailable_model:
                unavailable.append(row[0])
            elif not exists or missing:
                failed.append(row[0])
        report("正在核对英文语音和中文字幕…")
        try:
            voices = voice_job.result()
        except (OSError, ValueError, KeyError, TypeError):
            voices = []
            voice_complete = False
        else:
            voice_complete = bool(voice.load_bundled(slug, assets)) or (
                cache / "voices" / slug / "index.json"
            ).is_file()

    if not ready:
        raise ValueError("没有安装成功的造型。已下载的文件会保留，可以重试。")
    return {
        "variants": ready,
        "resource_stems": [stem for _, stem in variants],
        "default": ready[0][1],
        "bundle": {
            "complete": not failed and voice_complete,
            "voices": len(voices),
            "voice_complete": voice_complete,
            "failed": failed,
            "unavailable": unavailable,
            "missing_files": missing_files,
        },
    }


# Browser runtimes required by stage.html. They are not redistributed with the
# source, so a fresh checkout fetches them once from their official CDNs.
RUNTIME_FILES = (
    ("cubism/core.js",
     "https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js",
     207155),
    ("cubism/pixi.js",
     "https://cdn.jsdelivr.net/npm/pixi.js@6.5.10/dist/browser/pixi.min.js",
     460333),
    ("cubism/display.js",
     "https://cdn.jsdelivr.net/npm/pixi-live2d-display@0.4.0/dist/cubism4.min.js",
     119922),
    ("spine-player.js",
     "https://cdn.jsdelivr.net/npm/@esotericsoftware/spine-player@4.2.51/dist/iife/spine-player.js",
     605272),
)


def runtime_present(assets):
    """True when every required runtime script exists and is non-empty."""
    l2d = assets / "l2d"
    return all((l2d / name).is_file() and (l2d / name).stat().st_size > 0
               for name, _, _ in RUNTIME_FILES)


def download_runtime(assets, report=lambda _message: None, progress=None):
    """Fetch the missing browser runtimes into assets/l2d.

    `report` receives a status line before each file starts; `progress` receives
    (done, total) as files complete, so a caller can drive a bar. Returns the
    list of file names written. Existing files are left untouched, so this is
    safe to call on every launch.
    """
    l2d = assets / "l2d"
    pending = [(name, url) for name, url, _expected in RUNTIME_FILES
               if not ((l2d / name).is_file() and (l2d / name).stat().st_size > 0)]
    total = len(pending)
    written = []
    if progress is not None:
        progress(0, total)
    for index, (name, url) in enumerate(pending, start=1):
        target = l2d / name
        report(f"正在下载运行库 {name.rsplit('/', 1)[-1]}…（{index}/{total}）")
        uttu.download(url, target)
        if not target.is_file() or target.stat().st_size < 1024:
            raise OSError(f"运行库下载不完整：{name}")
        written.append(name)
        if progress is not None:
            progress(index, total)
    return written
