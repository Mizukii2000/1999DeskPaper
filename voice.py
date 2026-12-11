"""English profile voice resources paired with their Chinese transcripts."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
import random
import re
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import quote

import uttu

pack_locks = {}
pack_gate = Lock()


def name_key(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


class VoicePanels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.tab = {}
        self.garments = {}
        self.panel = None
        self.row = None

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        classes = (attrs.get("class") or "").split()
        if attrs.get("data-garments-data"):
            try:
                garments = json.loads(attrs["data-garments-data"])
                for item in garments:
                    en = (item.get("name") or {}).get("en")
                    if en:
                        self.garments[name_key(en)] = str(item["id"])
            except (AttributeError, KeyError, TypeError, ValueError):
                pass
        if "voice-garment-tab" in classes:
            self.tab[attrs.get("data-garment-index")] = name_key(attrs.get("data-voice-garment-name"))
        if "voice-garment-panel" in classes:
            self.finish_row()
            self.panel = attrs.get("data-garment-index")
        if "voice-line-row" in classes:
            self.finish_row()
            if self.panel is not None:
                self.row = {"panel": self.panel}
        if self.row is not None:
            if attrs.get("data-zh"):
                self.row["text"] = clean_transcript(attrs["data-zh"])
            if attrs.get("data-audio-path"):
                self.row["path"] = attrs["data-audio-path"]

    def finish_row(self):
        if self.row and self.row.get("text") and self.row.get("path"):
            self.rows.append(self.row)
        self.row = None


def clean_transcript(text):
    text = unescape(text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    return re.sub(r"<[^>]+>", "", text).strip()


def voice_rows(html):
    parser = VoicePanels()
    parser.feed(html)
    parser.finish_row()
    result = {}
    for row in parser.rows:
        path = row["path"]
        if not re.fullmatch(r"(?:[a-z0-9_-]+/)*[a-z0-9_-]+", path, flags=re.I):
            continue
        text = row["text"]
        if not re.search(r"[\u3400-\u9fff]", text):
            continue
        name = parser.tab.get(row["panel"], "")
        stem = parser.garments.get(name, "") if name != "default" else ""
        result.setdefault(path, (text, stem))
    return result


def load_bundled(slug, assets):
    return load_index(assets / "voices" / slug)


def load_index(folder, filename="index.json"):
    try:
        rows = json.loads((folder / filename).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [(folder / row["file"], row["text"], row.get("stem", "")) for row in rows
            if (folder / row["file"]).is_file()]


def voice_pack(slug, cache, assets):
    if not slug or not re.fullmatch(r"[\w.-]+", slug) or slug in (".", ".."):
        return []
    bundled = load_bundled(slug, assets)
    if bundled:
        return bundled
    folder = cache / "voices" / slug
    with pack_gate:
        lock = pack_locks.setdefault(slug, Lock())
    with lock:
        installed = load_index(folder)
        index_path = folder / "index.json"
        try:
            recorded = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            recorded = None
        if recorded and isinstance(recorded, list) and len(installed) == len(recorded):
            return installed
        rows = voice_rows(uttu.read(f"{uttu.SITE}/profiles/{quote(slug, safe='')}/?page=info&tab=voice"))

        def fetch(item):
            relative, (text, stem) = item
            name = sha256(relative.encode()).hexdigest()[:24] + ".ogg"
            try:
                path = uttu.download(f"https://voice.merui.net/en/{quote(relative)}.ogg", folder / name)
                with path.open("rb") as file:
                    valid = file.read(4) == b"OggS"
                if not valid:
                    path.unlink(missing_ok=True)
                    return None, True
            except HTTPError as error:
                return None, error.code != 404
            except OSError:
                return None, True
            return {"file": name, "text": text, "stem": stem}, False

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(fetch, rows.items()))
        index = [row for row, _ in results if row]
        folder.mkdir(parents=True, exist_ok=True)
        # A later launch can retry transient failures and reuse clips already downloaded.
        if index or not any(failed for _, failed in results):
            filename = "partial.json" if any(failed for _, failed in results) else "index.json"
            temporary = folder / (filename + ".tmp")
            temporary.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
            temporary.replace(folder / filename)
        return [(folder / row["file"], row["text"], row["stem"]) for row in index]


def choose_voice(slug, stem, cache, assets, previous=None, *, allow_download=True):
    existing = load_bundled(slug, assets)
    if not existing:
        folder = cache / "voices" / slug
        existing = load_index(folder)
        if not existing:
            existing = load_index(folder, "partial.json")
        if not existing and allow_download:
            existing = voice_pack(slug, cache, assets)
    matching = [row for row in existing if row[2] == stem]
    generic = [row for row in existing if not row[2]]
    candidates = matching or generic or existing
    return random.choice([row for row in candidates if row[0].name != previous] or candidates) if candidates else None


EXPRESSION_MOTIONS = {
    "warm": ("t_kaixin", "t_lianhong"),
    "curious": ("t_chijing",),
    "somber": ("t_nanguo", "t_moai"),
    "serious": ("t_yansu", "t_shengqi"),
    "firm": ("t_shengqi", "t_yansu"),
}

# Preserve authored mouth shape, facial parts, brows and eyes. Mouth opening
# is controlled independently by the audio signal.
FACE_CHANNEL = re.compile(r"Param(?:MouthForm|Brow|Eye[LR]|kx|bq|Cheek|Blush|Face)", re.I)


@lru_cache(maxsize=4)
def _load_moods(path, stamp):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def voice_moods(assets):
    # Keyed on file mtime so editing moods.json takes effect without a restart.
    path = assets / "voices" / "moods.json"
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return {}
    return _load_moods(path, stamp)


def voice_mood(slug, transcript, assets):
    text = re.sub(r"\s+", "", clean_transcript(transcript))
    fingerprint = sha256(text.encode()).hexdigest()[:24]
    return voice_moods(assets).get(slug, {}).get(fingerprint)


def sample_pose(motion):
    midpoint = motion["Meta"]["Duration"] / 2
    pose = {}
    for curve in motion["Curves"]:
        name = curve["Id"]
        if curve["Target"] != "Parameter" or not FACE_CHANNEL.match(name):
            continue
        segments = curve["Segments"]
        nodes = [segments[:2]]
        index = 2
        while index < len(segments):
            size = 7 if segments[index] == 1 else 3
            nodes.append(segments[index + size - 2:index + size])
            index += size
        # Closed-mouth variants are usually static. For animated expressions
        # take the authored pose nearest the middle instead of repeating it.
        _, value = min(nodes, key=lambda node: abs(node[0] - midpoint))
        pose[name] = value
    return pose


def voice_expression(stem, mood, cache, assets, *, allow_download=True):
    names = EXPRESSION_MOTIONS.get(mood, ())
    if not names or not stem.isdigit():
        return {}
    bundled = assets / "l2d" / "expressions" / stem
    for name in names:
        file = bundled / (name + ".motion3.json")
        if file.is_file():
            return sample_pose(json.loads(file.read_text(encoding="utf-8")))
    # A complete bundled directory is authoritative about this variant's
    # expression choices. Missing expressions stay neutral when offline.
    if bundled.is_dir():
        return {}
    folder = cache / "l2d" / "interactions" / stem
    base = f"{uttu.MODELS}/{stem}/"
    catalog = folder / "catalog.json"
    if not catalog.is_file():
        if not allow_download:
            return {}
        uttu.download(base + f"{stem}.model3.json", catalog)
    groups = json.loads(catalog.read_text(encoding="utf-8"))["FileReferences"].get("Motions", {})
    for name in names:
        for group in (name + "_bizui", name):
            for motion in groups.get(group, ()):
                path = motion.get("File", "")
                if not re.fullmatch(r"motions/[\w.-]+\.motion3\.json", path):
                    continue
                try:
                    file = folder / path
                    if not file.is_file():
                        if not allow_download:
                            continue
                        uttu.download(base + quote(path), file)
                    return sample_pose(json.loads(file.read_text(encoding="utf-8")))
                except HTTPError as error:
                    if error.code != 404:
                        raise
    return {}


FACIAL_EXPRESSIONS = {
    "warm": ("e_kaixin", "e_biyanxiao", "e_lianhong"),
    "curious": ("e_chijing",),
    "somber": ("e_nanguo", "e_moai"),
    "serious": ("e_yansu", "e_shengqi"),
    "firm": ("e_shengqi", "e_yansu"),
}


def read_face(file):
    data = json.loads(file.read_text(encoding="utf-8"))
    return data.get("Parameters", [])


def facial_expression(stem, mood, cache, assets, *, allow_download=True):
    names = FACIAL_EXPRESSIONS.get(mood, ())
    if not names or not stem.isdigit():
        return []
    bundled = assets / "l2d" / "facial-expressions" / stem
    for name in names:
        file = bundled / f"{name}.exp3.json"
        if file.is_file():
            return read_face(file)
    if bundled.is_dir():
        return []
    folder = cache / "l2d" / "interactions" / stem
    base = f"{uttu.MODELS}/{stem}/"
    catalog = folder / "catalog.json"
    if not catalog.is_file():
        if not allow_download:
            return []
        uttu.download(base + f"{stem}.model3.json", catalog)
    entries = json.loads(catalog.read_text(encoding="utf-8"))["FileReferences"].get("Expressions", [])
    files = {item["Name"]: item["File"] for item in entries}
    for name in names:
        relative = files.get(name, "")
        if not re.fullmatch(r"expressions/[\w.-]+\.exp3\.json", relative):
            continue
        try:
            file = folder / relative
            if not file.is_file():
                if not allow_download:
                    continue
                uttu.download(base + quote(relative), file)
            return read_face(file)
        except HTTPError as error:
            if error.code != 404:
                raise
    return []
