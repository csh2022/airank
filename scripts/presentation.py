"""Reader-facing Markdown for AI Rank's GitHub pages."""

import html
import re
import unicodedata
from urllib.parse import parse_qs, urlparse

GROUPS = ("Open Source", "Models", "Apps")
PRIMARY = {("Open Source", "repos"), ("Models", "usage"), ("Apps", "usage")}
HOME_KEYS = {"Open Source": "repos", "Models": "usage", "Apps": "usage"}
PERIOD_TITLES = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly"}
STANDING_TITLES = {"projects": "Projects", "models": "Models", "apps": "Apps"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")

MODEL_CATEGORIES = ("text", "image", "embeddings", "rerank", "video", "speech", "transcription", "batch")
RATING_CATEGORIES = ("overall", "coding", "chinese", "math", "creative-writing", "instruction-following", "multi-turn")
APP_CATEGORIES = ("all", "coding", "creative", "productivity", "entertainment")
APP_SORTS = ("popular", "trending")
LOCATIONS = ("countries", "cities")
LOCATION_METRICS = ("repos", "stars", "devs")

SECTION_ORDER = {
    "Open Source": ("repos", "devs", "bots", *(f"{place}-total-{metric}" for place in LOCATIONS
                                               for metric in LOCATION_METRICS)),
    "Models": ("usage", *MODEL_CATEGORIES),
    "Apps": ("usage", *(f"{category}-{sort}" for category in APP_CATEGORIES for sort in APP_SORTS)),
}
STANDING_ORDER = {
    "Open Source": ("star-7d", "stars"),
    "Models": (*MODEL_CATEGORIES, *RATING_CATEGORIES),
    "Apps": SECTION_ORDER["Apps"][1:],
}
WINDOWS = {"day": "Daily", "week": "Weekly", "month": "Monthly", "rated": "Ratings"}
STANDING_PRIMARY = {"text", "all-popular", "overall"}
FAMILIES = (("devs", "Developers and bots"), ("bots", "Developers and bots"),
            ("countries-", "Countries"), ("cities-", "Cities"))

DESCRIPTION_WIDTH = 140
HOME_ROWS = 5
GAIN_FIELDS = {"star_1d", "star_7d", "gain", "token_delta"}
NAME_LABELS = {"repo": "Project", "User": "Developer", "login": "Bot"}
PATH_LABELS = {"/models": "Model", "/apps": "App"}
REGION_LABELS = {"countries": "Country", "cities": "City"}
USAGE_SOURCE = "[OpenRouter](https://openrouter.ai) (CC BY 4.0)"
OLD_META = re.compile(r"^(?:Data: (?P<window>.+?) · )?\[Full ranking on AI Rank →\]\((?P<link>[^)\s]+)\)$")


def cell(value):
    return html.escape(str(value), quote=False).replace("|", "&#124;").replace(
        "[", "&#91;").replace("]", "&#93;").replace("\\", "&#92;").replace("`", "&#96;").replace(
        "\r", " ").replace("\n", " ")


def anchor(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def clip(text, limit=DESCRIPTION_WIDTH):
    """Shorten to a display width, counting wide CJK characters double."""
    text = " ".join(str(text).split())
    used = 0
    for index, char in enumerate(text):
        used += 2 if unicodedata.east_asian_width(char) in "WF" else 1
        if used > limit:
            break
    else:
        return text
    cut = text[:index]
    end = max(cut.rfind(mark) for mark in (". ", "! ", "? ", "。", "！", "？"))
    if end >= len(cut) // 2:
        return cut[:end + 1]
    space = cut.rfind(" ")
    if space >= len(cut) // 2:
        cut = cut[:space]
    return cut.rstrip(" ,.;:-–—|｜，、") + "…"


def description(row):
    text = row.get("description")
    return cell(clip(text)) if isinstance(text, str) and text.strip() else ""


def figure(value, field):
    if isinstance(value, int) and not isinstance(value, bool):
        text = f"{value:,}"
        return f"+{text}" if field in GAIN_FIELDS and value > 0 else text
    return cell(value)


def column(name, link):
    parsed = urlparse(link)
    region = parse_qs(parsed.query).get("region", [""])[0]
    if region in REGION_LABELS:
        return REGION_LABELS[region]
    for prefix, label in PATH_LABELS.items():
        if parsed.path.startswith(prefix):
            return label
    return NAME_LABELS.get(name, "Name")


def meta_line(window, link):
    parts = [f"Data: {window}"] if window else []
    parts.append(f"[Full ranking on AI Rank ↗]({link})")
    return f"<sub>{' · '.join(parts)}</sub>"


def render_board(title, link, rows, name, metric, limit, detail=None, window=None):
    rows = (rows or [])[:limit]
    described = any(description(row) for row in rows)
    lines = [f"| # | {column(name, link)} | {cell(metric[0])} |", "| ---: | :--- | ---: |"]
    seen = set()
    for row in rows:
        label = row.get(name)
        value = row.get(metric[1])
        identity = row.get("app_id", row.get("model_id", label))
        if not isinstance(label, str) or not label.strip() or value is None or identity in seen:
            raise ValueError(f"Invalid or duplicate ranking row for {name}")
        seen.add(identity)
        entry = f"[{cell(label)}]({detail(label)})" if detail else cell(label)
        if described:
            entry = f"**{entry}**"
        summary = description(row)
        if summary:
            entry += f"<br>{summary}"
        lines.append(f"| {len(seen)} | {entry} | {figure(value, metric[1])} |")
    if not seen:
        return ""
    return f"### {cell(title)}\n\n{meta_line(cell(window) if window else None, link)}\n\n" + "\n".join(lines) + "\n"


def tidy(body):
    """Bring boards stored by earlier layouts in line with the current one."""
    lines = []
    for line in body.strip().splitlines():
        match = OLD_META.match(line)
        if match:
            line = meta_line(match["window"], match["link"])
        lines.append(re.sub(r"<br><sub>[^|]*?</sub>", "", line))
    return "\n".join(lines)


def block(group, key, body):
    return [f'<a id="{anchor(f"{group}-{key}")}"></a>', "",
            f"<!-- board: {group}/{key} -->", tidy(body), "<!-- end board -->", ""]


def family(group, key):
    if group == "Open Source":
        for prefix, label in FAMILIES:
            if key.startswith(prefix):
                return label
    return "More rankings"


def layout(group, items, primary):
    lines, folds = [], {}
    for key, body in items:
        if primary(key):
            lines.extend(block(group, key, body))
        else:
            folds.setdefault(family(group, key), []).append((key, body))
    for label, boards in folds.items():
        lines.extend(["<details>", f"<summary><b>{label}</b></summary>", ""])
        for key, body in boards:
            lines.extend(block(group, key, body))
        lines.extend(["</details>", ""])
    return lines


def rank(order, key):
    return order.index(key) if key in order else len(order)


def footer(site_link, usage, about=None):
    parts = [f"Rankings by [AI Rank]({site_link})"]
    if usage:
        parts.append(f"Model and app usage from {USAGE_SOURCE}")
    if about:
        parts.append(f"[About the data]({about})")
    return ["---", "", f"<sub>{' · '.join(parts)}</sub>"]


def render_edition(identifier, period, sections, site_link):
    nav = [f"[{group}](#{anchor(group)})" for group in GROUPS]
    nav += [f"[All {period} editions](../README.md)", f"[airanks.app ↗]({site_link})"]
    lines = [f"# AI Rank {PERIOD_TITLES.get(period, period.title())} · {identifier}", "",
             f"<sub>{' · '.join(nav)}</sub>", ""]
    usage = False
    for group in GROUPS:
        lines.extend([f"## {group}", ""])
        items = sorted(((key, body) for (section, key), body in sections.items() if section == group),
                       key=lambda item: rank(SECTION_ORDER[group], item[0]))
        if not items:
            lines.extend(["_No ranking available for this edition._", ""])
            continue
        usage = usage or group != "Open Source"
        lines.extend(layout(group, items, lambda key: (group, key) in PRIMARY))
    lines.extend(footer(site_link, usage, "../../docs/methodology.md"))
    return "\n".join(lines) + "\n"


def split(key):
    window, _, rest = key.partition("-")
    return (window, rest) if window in WINDOWS and rest else (None, key)


def render_standings(group, sections, site_link):
    windows = {}
    for (section, key), body in sections.items():
        if section == group:
            window, rest = split(key)
            windows.setdefault(window, []).append((rest, key, body))
    order = list(WINDOWS)
    present = sorted(windows, key=lambda window: -1 if window is None else rank(order, window))
    nav = [f"[{WINDOWS[window]}](#{anchor(WINDOWS[window])})" for window in present if window]
    nav += ["[AI Rank home](../README.md)", f"[airanks.app ↗]({site_link})"]
    lines = [f"# AI Rank · {group}", "", f"<sub>{' · '.join(nav)}</sub>", ""]
    for window in present:
        items = sorted(windows[window], key=lambda item: rank(STANDING_ORDER.get(group, ()), item[0]))
        if window:
            lines.extend([f"## {WINDOWS[window]}", ""])
        primary = {key for rest, key, _ in items if window is None or rest in STANDING_PRIMARY}
        lines.extend(layout(group, [(key, body) for _, key, body in items], primary.__contains__))
    if not windows:
        lines.extend(["_No ranking available yet._", ""])
    lines.extend(footer(site_link, group != "Open Source", "../docs/methodology.md"))
    return "\n".join(lines) + "\n"


def preview(text, rows=HOME_ROWS):
    lines = tidy(text).splitlines()
    title = next((line[4:] for line in lines if line.startswith("### ")), "")
    return title, [line for line in lines if line.startswith("|")][:rows + 2]


def home_nav(links):
    editions = [f"[{PERIOD_TITLES[key]}]({target})" for key, target in links.items() if key in PERIOD_TITLES]
    standings = [f"[{STANDING_TITLES.get(key, key.title())}]({target})" for key, target in links.items()
                 if key not in PERIOD_TITLES and key != "methodology"]
    rows = []
    if editions:
        rows.append("Editions: " + " · ".join(editions))
    if standings:
        rows.append("Current standings: " + " · ".join(standings))
    return "<br>".join(rows)


def render_home(previews, links, site_link):
    lines = ['<div align="center">', "", "# AI Rank", "",
             "Rising open-source AI projects and the most-used AI models and apps.", "",
             f"**[Explore live rankings on airanks.app →]({site_link})**", ""]
    nav = home_nav(links)
    if nav:
        lines.extend([nav, ""])
    lines.extend(["</div>", ""])
    usage = False
    for group in GROUPS:
        lines.extend([f"## {group}", ""])
        item = previews.get(group) or {}
        text = item.get("text") or ""
        if not text.strip():
            lines.extend(["_No ranking available yet._", ""])
            continue
        usage = usage or group != "Open Source"
        if not text.lstrip().startswith("### "):
            # A previously rendered home section, kept verbatim with its own Data line.
            body = [text.strip()]
        else:
            title, table = preview(text)
            date = item["date"]
            more = [f"[Full ranking on AI Rank →]({item['full_url']})"]
            if item.get("archive"):
                more.append(f"[{date} edition]({item['archive']})")
            label = f"{title} · " if title else ""
            body = [f"<sub>{label}Data: {date}</sub>", "", *table, "", " · ".join(more)]
        lines.extend([f"<!-- board: {group}/{HOME_KEYS[group]} -->", *body, "<!-- end board -->", ""])
    lines.extend(footer(site_link, usage, links.get("methodology")))
    return "\n".join(lines) + "\n"


def short(period, title):
    if period == "monthly" and re.fullmatch(r"\d{4}-\d{2}", title) and 1 <= int(title[5:]) <= 12:
        return MONTHS[int(title[5:]) - 1]
    if period == "weekly" and re.fullmatch(r"\d{4}-W\d{2}", title):
        return title[5:]
    return title


def render_index(period, paths):
    lines = [f"# AI Rank {PERIOD_TITLES.get(period, period.title())}", "",
             "<sub>[AI Rank home](../README.md)</sub>", ""]
    if paths:
        lines.extend([f"**Latest edition:** [{cell(paths[0][0])}]({paths[0][1]})", ""])
    years = {}
    for title, target in paths:
        years.setdefault(str(title)[:4], []).append((str(title), target))
    for year, items in years.items():
        lines.extend([f"## {year}", ""])
        if period != "daily":
            lines.extend([" · ".join(f"[{cell(short(period, title))}]({target})" for title, target in items), ""])
            continue
        months = {}
        for title, target in items:
            day = re.fullmatch(r"\d{4}-(\d{2})-(\d{2})", title)
            month = MONTHS[int(day[1]) - 1] if day and 1 <= int(day[1]) <= 12 else "Other"
            label = str(int(day[2])) if day else cell(title)
            months.setdefault(month, []).append(f"[{label}]({target})")
        for month, days in months.items():
            lines.extend([f"**{month}** · " + " · ".join(days), ""])
    return "\n".join(lines).rstrip() + "\n"
