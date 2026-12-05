"""Reader-facing Markdown for AI Rank's GitHub editions."""

import html
import re
from urllib.parse import urlparse

GROUPS = ("Open Source", "Models", "Apps")
HOME_KEYS = {"Open Source": "repos", "Models": "usage", "Apps": "usage"}
KEY_ORDER = ("repos", "devs", "bots", "usage")
PERIOD_TITLES = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly"}
HOME_ROWS = 5
DESCRIPTION_LIMIT = 220
TAG_LIMIT = 3
GAIN_FIELDS = {"star_1d", "gain", "token_delta"}
NAME_LABELS = {"repo": "Project", "User": "Developer", "login": "Bot"}
PATH_LABELS = {"/models": "Model", "/apps": "App"}
USAGE_SOURCE = "[OpenRouter](https://openrouter.ai) (CC BY 4.0)"


def cell(value):
    return html.escape(str(value), quote=False).replace("|", "&#124;").replace(
        "[", "&#91;").replace("]", "&#93;").replace("\\", "&#92;").replace("`", "&#96;").replace(
        "\r", " ").replace("\n", " ")


def anchor(*parts):
    return "-".join(re.sub(r"[^a-z0-9]+", "-", part.lower()).strip("-") for part in parts)


def clip(text, limit=DESCRIPTION_LIMIT):
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if end >= limit // 2:
        return cut[:end + 1]
    return cut.rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"


def describe(row):
    lines = []
    description = row.get("description")
    if isinstance(description, str) and description.strip():
        lines.append(cell(clip(description)))
    facts = []
    language = row.get("language")
    if isinstance(language, str) and language.strip():
        facts.append(cell(language.strip()))
    total = row.get("stars", row.get("to"))
    if isinstance(total, int) and not isinstance(total, bool):
        facts.append(f"{total:,} stars")
    tags = row.get("tags")
    if isinstance(tags, list):
        facts.extend(cell(tag.strip()) for tag in tags[:TAG_LIMIT] if isinstance(tag, str) and tag.strip())
    if facts:
        lines.append(f"<sub>{' · '.join(facts)}</sub>")
    return lines


def figure(value, field):
    if isinstance(value, int) and not isinstance(value, bool):
        text = f"{value:,}"
        return f"+{text}" if field in GAIN_FIELDS and value > 0 else text
    return cell(value)


def column(name, link):
    path = urlparse(link).path
    for prefix, label in PATH_LABELS.items():
        if path.startswith(prefix):
            return label
    return NAME_LABELS.get(name, "Name")


def render_board(title, link, rows, name, metric, limit, detail=None, window=None):
    lines = [f"| # | {column(name, link)} | {metric[0]} |", "| ---: | :--- | ---: |"]
    seen = set()
    for row in (rows or [])[:limit]:
        label = row.get(name)
        value = row.get(metric[1])
        identity = row.get("app_id", row.get("model_id", label))
        if not isinstance(label, str) or not label.strip() or value is None or identity in seen:
            raise ValueError(f"Invalid or duplicate ranking row for {name}")
        seen.add(identity)
        entry = f"**[{cell(label)}]({detail(label)})**" if detail else f"**{cell(label)}**"
        entry = "<br>".join([entry, *describe(row)])
        lines.append(f"| {len(seen)} | {entry} | {figure(value, metric[1])} |")
    if not seen:
        return ""
    meta = f"[Full ranking on AI Rank →]({link})"
    if window:
        meta = f"Data: {cell(window)} · {meta}"
    return f"### {cell(title)}\n\n{meta}\n\n" + "\n".join(lines) + "\n"


def footer(site_link, usage):
    text = f"Rankings by [AI Rank]({site_link})."
    if usage:
        text += f" Model and app usage data from {USAGE_SOURCE}."
    return f"<sub>{text}</sub>"


def ordered(sections, group):
    keys = [key for section, key in sections if section == group]
    return sorted(keys, key=lambda key: (
        KEY_ORDER.index(key) if key in KEY_ORDER else len(KEY_ORDER), keys.index(key)))


def render_edition(identifier, period, sections, site_link):
    nav = [f"[{group}](#{anchor(group)})" for group in GROUPS]
    nav += [f"[All {period} editions](../README.md)", f"[airanks.app ↗]({site_link})"]
    lines = [f"# AI Rank {PERIOD_TITLES.get(period, period.title())} · {identifier}", "",
             " · ".join(nav), ""]
    usage = False
    for group in GROUPS:
        lines.extend([f"## {group}", ""])
        keys = ordered(sections, group)
        if not keys:
            lines.extend(["_No ranking available for this edition._", ""])
        for key in keys:
            usage = usage or group != "Open Source"
            lines.extend([f'<a id="{anchor(group, key)}"></a>', "",
                          f"<!-- board: {group}/{key} -->", sections[(group, key)].rstrip(),
                          "<!-- end board -->", ""])
    lines.extend(["---", "", footer(site_link, usage)])
    return "\n".join(lines) + "\n"


def preview(text, rows=HOME_ROWS):
    lines = text.splitlines()
    title = next((line[4:] for line in lines if line.startswith("### ")), "")
    return title, [line for line in lines if line.startswith("|")][:rows + 2]


def render_home(previews, links, site_link):
    archive = " · ".join(f"[{PERIOD_TITLES.get(period, period.title())}]({target})"
                         for period, target in links.items())
    lines = ['<div align="center">', "", "# AI Rank", "",
             "Rising open-source AI projects and the most-used AI models and apps, updated daily.", "",
             f"**[Explore the live rankings on airanks.app →]({site_link})**", ""]
    if archive:
        lines.extend([f"Past editions: {archive}", ""])
    lines.extend(["</div>", ""])
    usage = False
    for group in GROUPS:
        lines.extend([f"## {group}", ""])
        item = previews.get(group)
        text = (item or {}).get("text") or ""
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
            body = [f"**{title}** · Data: {date}", "", *table, "", " · ".join(more)]
        lines.extend([f"<!-- board: {group}/{HOME_KEYS[group]} -->", *body, "<!-- end board -->", ""])
    lines.extend(["---", "", footer(site_link, usage)])
    return "\n".join(lines) + "\n"


def render_index(period, paths):
    lines = [f"# AI Rank {PERIOD_TITLES.get(period, period.title())}", ""]
    nav = ["[AI Rank home](../README.md)"]
    if paths:
        nav.insert(0, f"**[Latest edition: {cell(paths[0][0])}]({paths[0][1]})**")
    lines.extend([" · ".join(nav), ""])
    years = {}
    for title, target in paths:
        years.setdefault(str(title)[:4], []).append(f"- [{cell(title)}]({target})")
    for year, items in years.items():
        lines.extend([f"## {year}", "", *items, ""])
    return "\n".join(lines).rstrip() + "\n"
