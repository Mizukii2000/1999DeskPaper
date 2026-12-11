"""UTTU catalog and local downloads for 1999Desk."""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.client import IncompleteRead
import json
from pathlib import Path, PurePosixPath
import re
import random
import ssl
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

SITE = "https://uttu.merui.net"
ART = "https://assets.merui.net"
MODELS = "https://model.merui.net/l2d"


def request(url):
    return urlopen(Request(url, headers={
        "Referer": SITE + "/", "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    }), timeout=35)


class IncompleteDownload(OSError):
    pass


def transient_error(error):
    if isinstance(error, HTTPError):
        return error.code in {408, 429, 500, 502, 503, 504}
    if isinstance(error, URLError):
        return not isinstance(error.reason, ssl.SSLCertVerificationError)
    return isinstance(error, (IncompleteDownload, IncompleteRead, ssl.SSLEOFError,
                              ConnectionError, TimeoutError))


def with_retry(operation):
    for delay in (0.35, 1.0, None):
        try:
            return operation()
        except (OSError, IncompleteRead) as error:
            if delay is None or not transient_error(error):
                raise
            sleep(delay)


def read(url):
    def retrieve():
        with request(url) as response:
            return response.read().decode("utf-8")

    return with_retry(retrieve)


def download(url, path):
    if path.is_file() and path.stat().st_size:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    return with_retry(lambda: download_once(url, path))


def download_once(url, path):
    if path.is_file() and path.stat().st_size:
        return path
    temporary = None
    try:
        with request(url) as response, NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            while chunk := response.read(256 * 1024):
                file.write(chunk)
            size = file.tell()
            expected = response.headers.get("Content-Length")
            if not size or (expected and size != int(expected)):
                raise IncompleteDownload("资源下载不完整")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


class Gallery(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = {}
        self.entry = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        key = attrs.get("data-img")
        if key and attrs.get("data-version") and re.fullmatch(r"[\w./-]+", key):
            version = attrs["data-version"]
            if re.fullmatch(r"\d+_\d+|s\d+|others", version):
                self.entry = (version, key)
        elif tag == "img" and self.entry:
            version, key = self.entry
            self.entry = None
            thumb = attrs.get("src", "")
            if thumb.startswith(ART + "/"):
                self.items.setdefault(version, []).append(
                    (attrs.get("alt") or PurePosixPath(key).stem, key, thumb)
                )


def backgrounds(html=None):
    if html is None:
        html = read(SITE + "/gallery/scrapbook/?type=backgrounds")
    match = re.search(r'id=["\']?bg-grid["\']?[\s>](.*?)(?=id=["\']?item-grid["\']?[\s>])',
                      html, re.S)
    parser = Gallery()
    if match:
        parser.feed(match[1])
    if not parser.items:
        raise ValueError("UTTU 未返回可用的背景分组")
    return parser.items


def wallpaper(entry, version, backgrounds):
    _, key, _ = entry
    relative = PurePosixPath(key)
    if any(part in ("/", "..") for part in relative.parts):
        raise ValueError("背景路径无效")
    relative = relative.with_suffix(".webp")
    url = f"{ART}/storybg/{quote(str(relative))}"
    try:
        return download(url, backgrounds / version / relative.name)
    except HTTPError as error:
        if error.code == 404:
            raise OSError("UTTU 上的这张壁纸已不可用。") from error
        if not transient_error(error):
            raise
        raise OSError("UTTU 暂时无法提供原图，已自动重试。请稍后再点这张壁纸。") from error
    except (OSError, IncompleteRead) as error:
        if not transient_error(error):
            raise
        raise OSError("下载原图时连接中断，已自动重试。请稍后再点这张壁纸。") from error


def characters(html=None):
    if html is None:
        html = read(SITE + "/profiles/")
    # The public character page embeds the same records used by its search UI.
    match = re.search(r"const\s+\w+=\[(?=\{ID:\d+,Name:)", html)
    if not match:
        raise ValueError("UTTU 未返回可用的人物目录")
    value = html[match.end() - 1:]
    value = re.sub(r'("(?:\\.|[^"\\])*")|([,{])([A-Za-z_]\w*):',
                   lambda m: m[1] or f'{m[2]}"{m[3]}":', value)
    records, _ = json.JSONDecoder().raw_decode(value)
    result = []
    for record in records:
        name = str(record.get("Name") or "")
        slug = re.sub(r"<[^>]+>", "", name).strip().lower().replace(" ", "_")
        slug = slug.replace("’", "").replace("'", "")
        if not slug:
            continue
        locale = record.get("LocaleName") or {}
        ident = int(record["ID"]) * 100 + 1
        result.append((str(locale.get("zh") or name), slug,
                       f"{ART}/headicon_small/{ident}.webp"))
    return sorted(result)


# Cached character catalogs from earlier versions contain English labels.
KNOWN_ZH_TITLES = {
    "312601": "默认",
    "312602": "孽的锁链",
    "312603": "镜廊宣言",
    "312606": "称量罪与理",
    "526501": "其他 1",
    "527801": "其他 1",
}


def variant_title(name, ident):
    if ident in KNOWN_ZH_TITLES:
        return KNOWN_ZH_TITLES[ident]
    if name.casefold() == "default":
        return "默认"
    return re.sub(r"^Other\s+(\d+)$", r"其他 \1", name, flags=re.I)


class Garments(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self.garment = None
        self.label = []
        self.localized = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("data-garments-data"):
            try:
                garments = json.loads(attrs["data-garments-data"])
                for item in garments:
                    name = item.get("name")
                    if isinstance(name, dict) and name.get("zh") not in (None, "", "N/A"):
                        self.localized[str(item["id"])] = name["zh"]
            except (ValueError, KeyError, TypeError):
                pass
        if tag == "button" and attrs.get("data-kind") == "l2d":
            self.garment = attrs.get("data-garment-id")
            self.label = []

    def handle_data(self, text):
        if self.garment and text.strip() not in ("", "?"):
            self.label.append(text.strip())

    def handle_endtag(self, tag):
        if tag == "button" and self.garment:
            if self.garment.isdigit() and self.garment not in {x[1] for x in self.items}:
                self.items.append((" ".join(self.label) or self.garment, self.garment))
            self.garment = None


def character_models(slug):
    page = Garments()
    page.feed(read(f"{SITE}/profiles/{quote(slug, safe='')}/"))
    return [(page.localized.get(stem) or variant_title(title, stem), stem)
            for title, stem in page.items]


def model_manifest(stem, cache):
    if not stem.isdigit():
        raise ValueError("人物模型编号无效")
    base = f"{MODELS}/{stem}/"
    folder = cache / "l2d" / "models" / stem
    manifest = folder / f"{stem}.model3.json"
    if complete_manifest(manifest):
        return manifest
    data = cubism_catalog(stem, cache)
    refs = data["FileReferences"]
    motions = refs.get("Motions", {})
    idle = motions.get("b_idle") or motions.get("Idle") or next(
        (value for name, value in motions.items() if "idle" in name.lower()), []
    )
    refs["Motions"] = {"Idle": idle}
    refs.pop("Expressions", None)
    for key in ("DisplayInfo", "Physics", "Pose", "UserData"):
        refs.pop(key, None)
    for item in model_files(refs):
        path = resource_path(item)
        download(base + quote(path.as_posix()), folder / path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False) as file:
            temporary = Path(file.name)
            json.dump(data, file, ensure_ascii=False)
        temporary.replace(manifest)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return manifest


def resource_path(item):
    path = PurePosixPath(item)
    if not item or path.is_absolute() or ".." in path.parts or "\\" in item or ":" in item:
        raise ValueError("人物资源路径无效")
    return path


def model_files(refs):
    motions = refs.get("Motions", {})
    return [refs["Moc"], *refs["Textures"], *(item["File"] for item in motions.get("Idle", ()))]


def complete_manifest(manifest):
    try:
        refs = json.loads(manifest.read_text(encoding="utf-8"))["FileReferences"]
        return all((manifest.parent / resource_path(item)).stat().st_size > 0 for item in model_files(refs))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def cubism_catalog(stem, cache):
    if not stem.isdigit():
        raise ValueError("人物模型编号无效")
    folder = cache / "l2d" / "interactions" / stem
    cached = download(f"{MODELS}/{stem}/{stem}.model3.json", folder / "catalog.json")
    return json.loads(cached.read_text(encoding="utf-8"))


def download_variant_library(stem, cache):
    """Cache the published Cubism motion, expression and optional support files."""
    refs = cubism_catalog(stem, cache)["FileReferences"]
    motion_paths = [
        item.get("File") for group in refs.get("Motions", {}).values() for item in group
    ]
    paths = motion_paths + [item.get("File") for item in refs.get("Expressions", ())]
    paths.extend(refs.get(key) for key in ("Physics", "Pose", "DisplayInfo", "UserData"))
    folder = cache / "l2d" / "interactions" / stem
    base = f"{MODELS}/{stem}/"
    def fetch(item):
        try:
            path = resource_path(item)
            download(base + quote(path.as_posix()), folder / path)
        except HTTPError as error:
            return "missing" if error.code == 404 else "failed"
        except (OSError, ValueError):
            return "failed"
        return "ready"

    with ThreadPoolExecutor(max_workers=4) as workers:
        status = list(workers.map(fetch, dict.fromkeys(path for path in paths if path)))
    return status.count("failed"), status.count("missing")


def cached_variant(stem, cache):
    if not stem.isdigit():
        return None
    folder = cache / "l2d" / "models" / stem
    manifest = folder / f"{stem}.model3.json"
    if complete_manifest(manifest):
        return manifest
    skeleton, atlas = folder / f"{stem}.skel", folder / f"{stem}.atlas"
    if skeleton.is_file() and atlas.is_file():
        pages = atlas_textures(atlas.read_text(encoding="utf-8"))
        if pages and all((folder / page).is_file() for page in pages):
            return skeleton
    return None


def atlas_textures(description):
    return re.findall(r"(?im)^([a-z0-9_.-]+\.(?:png|webp|jpe?g))\s*$", description)


def is_body_motion(name):
    return (re.match(r"(?i)^(?:b_|tap|click|touch|interact)", name)
            and not re.search(
                r"(?i)(?:^|_)(?:idle|loop|start|end|enter|exit|transition)(?:$|_)|\d$",
                name,
            ))


def body_motion_files(catalog):
    motions = catalog["FileReferences"].get("Motions", {})
    return [
        filename
        for group, clips in motions.items() if is_body_motion(group)
        for clip in clips
        if re.fullmatch(r"(?:motions/[\w.-]+/|motions/)[\w.-]+\.motion3\.json",
                        filename := clip.get("File", ""))
    ]


def cached_interaction_motions(stem, cache, bundled):
    folders = (
        bundled / "l2d" / "cubism" / stem / "motions",
        bundled / "l2d" / "interaction-motions" / stem,
        cache / "l2d" / "interactions" / stem / "motions",
    )
    files = {
        path.name: path
        for folder in reversed(folders)
        for path in folder.rglob("*.motion3.json")
        if is_body_motion(path.name.removesuffix(".motion3.json")) and path.stat().st_size
    }
    cached_folder = cache / "l2d" / "interactions" / stem
    try:
        catalog = json.loads((cached_folder / "catalog.json").read_text(encoding="utf-8"))
        for relative in body_motion_files(catalog):
            path = cached_folder / resource_path(relative)
            if path.is_file() and path.stat().st_size:
                files.setdefault(path.name, path)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return files


def interaction_motion(stem, cache, bundled, previous=None):
    """Pick from local files only. The click never waits for a download."""
    if not stem.isdigit():
        return None
    files = cached_interaction_motions(stem, cache, bundled)
    alternatives = [path for name, path in files.items() if name != previous]
    return random.choice(alternatives or list(files.values())) if files else None


def preload_interaction_motions(stem, cache, bundled, limit=3):
    if not stem.isdigit():
        return
    cached = cached_interaction_motions(stem, cache, bundled)
    if len(cached) >= limit:
        return
    folder = cache / "l2d" / "interactions" / stem
    base = f"{MODELS}/{stem}/"
    candidates = body_motion_files(cubism_catalog(stem, cache))
    for filename in dict.fromkeys(candidates):
        path = folder / filename
        if path.name in cached:
            continue
        try:
            download(base + quote(filename), path)
        except HTTPError as error:
            if error.code == 404:
                continue
            raise
        cached[path.name] = path
        if len(cached) >= limit:
            break


def variant_resource(stem, cache):
    cached = cached_variant(stem, cache)
    if cached:
        return cached
    try:
        return model_manifest(stem, cache)
    except HTTPError as error:
        if error.code != 404:
            raise
    for path in ("spine", "spine/cg"):
        base = f"https://model.merui.net/{path}/{stem}/"
        folder = cache / "l2d" / "models" / stem
        atlas = folder / f"{stem}.atlas"
        try:
            description = read(base + atlas.name) if not atlas.is_file() else atlas.read_text(encoding="utf-8")
        except HTTPError as error:
            if error.code != 404:
                raise
            last_error = error
            continue
        textures = atlas_textures(description)
        if not textures:
            raise ValueError("造型贴图清单无效")
        for name in textures:
            download(base + quote(name), folder / name)
        atlas.parent.mkdir(parents=True, exist_ok=True)
        atlas.write_text(description, encoding="utf-8")
        skeleton = folder / f"{stem}.skel"
        return download(base + skeleton.name, skeleton)
    raise last_error


def first_available(variants, cache):
    for title, stem in variants:
        try:
            return title, stem, variant_resource(stem, cache)
        except HTTPError as error:
            if error.code != 404:
                raise
    raise ValueError("该人物暂无可用的 Cubism L2D 模型")

