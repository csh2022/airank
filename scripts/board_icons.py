"""Build README badges from the same icon sources and styling as AI Rank's website."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import subprocess
from typing import NamedTuple
from urllib.parse import quote, urlencode

SITE = "https://airanks.app"
ASSET_DIR = "assets/board-icons"
PNG = b"\x89PNG\r\n\x1a\n"
PALETTE = (("#818CF8", "#4F46E5"), ("#60A5FA", "#2563EB"), ("#38BDF8", "#0369A1"),
           ("#22D3EE", "#0E7490"), ("#5EEAD4", "#0F766E"), ("#A5B4FC", "#6366F1"))
MODELS = json.loads(Path(__file__).with_name("model-icons.json").read_text())


class Icon(NamedTuple):
    kind: str
    label: str
    sources: tuple[str, ...] = ()
    template: bool = False


def model_asset(provider, model):
    exact = MODELS["providers"].get(provider.lower().strip())
    if exact:
        return exact
    name = model.lower().strip()
    prefixes = MODELS["prefixes"]
    for part in (name.rsplit("/", 1)[-1], name):
        token = re.match(r"[^\W_]+", part)
        if token and token[0] in prefixes:
            return prefixes[token[0]]
        prefix = max((p for p in prefixes if len(p) >= 3 and part.startswith(p)),
                     key=len, default="")
        if prefix:
            return prefixes[prefix]
    return None


def icon_for(row, field):
    label = row[field]
    if field in ("repo", "User", "login"):
        owner = label.split("/", 1)[0].removesuffix("[bot]").lower()
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,38})", owner):
            return Icon("owner", owner)
        query = urlencode({"url": f"https://avatars.githubusercontent.com/{owner}?s=64"})
        return Icon("owner", owner, (f"{SITE}/api/v1/readme-image?{query}",
                                     f"{SITE}/api/v1/avatar/{quote(owner)}"))
    if field != "name":
        return None
    if "app_id" in row:
        app_id = row["app_id"]
        urls = (f"{SITE}/api/v1/apps/openrouter/icon/app-{app_id}",) if (
            row.get("has_icon") and isinstance(app_id, int) and app_id > 0
        ) else ()
        return Icon("app", label, urls)
    if any(key in row for key in ("model_id", "provider", "organization")):
        provider = row.get("provider") or row.get("organization") or ""
        model = row.get("model_id") or label
        asset = model_asset(provider, model)
        fmt = "png" if asset in MODELS["png"] else "svg"
        urls = (f"{SITE}/providers/{asset}.{fmt}",) if asset else ()
        return Icon("model", provider.strip() or model, urls, asset in MODELS["template"])
    return None


def download(url):
    try:
        content = subprocess.check_output(
            ["curl", "-fsSL", "--proto", "=https", "--max-time", "5",
             "--max-filesize", "262144", url], stderr=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError:
        return None
    if content.startswith(PNG):
        mime = "image/png"
    elif content.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        mime = "image/webp"
    elif content.startswith((b"GIF87a", b"GIF89a")):
        mime = "image/gif"
    elif url.startswith(f"{SITE}/providers/") and b"<svg" in content[:1024]:
        mime = "image/svg+xml"
    else:
        return None
    return f"data:{mime};base64,{b64encode(content).decode('ascii')}"


def monogram(label):
    palette_slot = 0xCBF29CE484222325
    for b in label.lower().encode():
        palette_slot = ((palette_slot ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    top, bottom = PALETTE[palette_slot % len(PALETTE)]
    parts = re.findall(r"[^\s\-_/]+", label)
    text = parts[0][0] if parts else "?"
    if len(parts) > 1 and parts[1][0].isalpha():
        text += parts[1][0]
    return (f'<defs><linearGradient id="color" x2="1" y2="1"><stop stop-color="{top}"/>'
            f'<stop offset="1" stop-color="{bottom}"/></linearGradient></defs>'
            '<circle cx="16" cy="16" r="16" fill="url(#color)"/>'
            '<text x="16" y="20.5" text-anchor="middle" font-family="sans-serif" font-size="12" '
            f'font-weight="700" fill="white">{escape(text.upper())}</text>')


def badge(icon, source):
    if not source:
        content = "<!-- fallback -->" + monogram(icon.label)
    else:
        model = icon.kind == "model"
        size = 18 if model else 32
        offset = (32 - size) // 2
        color = {"owner": "#1e2140", "model": "url(#orbit)", "app": "white"}[icon.kind]
        tint = ' filter="url(#white)"' if icon.template else ""
        ratio = "meet" if model else "slice"
        content = (
            '<defs><clipPath id="circle"><circle cx="16" cy="16" r="16"/></clipPath>'
            '<radialGradient id="orbit" cx="25%" cy="20%" r="75%">'
            '<stop stop-color="#1c2146"/><stop offset="1" stop-color="#0b0d1f"/></radialGradient>'
            '<filter id="white" color-interpolation-filters="sRGB">'
            '<feColorMatrix type="matrix" values="0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 0 1 0"/>'
            '</filter></defs>'
            f'<circle cx="16" cy="16" r="16" fill="{color}"/>'
            f'<image href="{source}" x="{offset}" y="{offset}" width="{size}" height="{size}" '
            f'preserveAspectRatio="xMidYMid {ratio}" clip-path="url(#circle)"{tint}/>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">'
        f'{content}</svg>\n'
    )


class IconStore:
    def __init__(self, root):
        self.root = root
        self.pending = {}

    def reference(self, row, field):
        icon = icon_for(row, field)
        if icon is None:
            return ""
        key = sha256(repr(icon).encode()).hexdigest()[:20]
        path = f"{ASSET_DIR}/{icon.kind}-{key}.svg"
        self.pending[path] = icon
        return f'<img src="{path}" width="24" height="24" align="absmiddle" alt=""> '

    def save(self):
        def save_one(item):
            path, icon = item
            dest = self.root / path
            if dest.exists() and (not icon.sources or "<!-- fallback -->" not in dest.read_text()):
                return
            source = next((img for url in icon.sources if (img := download(url))), None)
            text = badge(icon, source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists() or dest.read_text() != text:
                dest.write_text(text)

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(save_one, self.pending.items()))
