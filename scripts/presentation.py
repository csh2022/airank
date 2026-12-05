"""Reader-facing Markdown for AI Rank's GitHub pages."""

import html
import re
import unicodedata
from urllib.parse import parse_qs, quote, urlparse

GROUPS = ("Open Source", "Models", "Apps")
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
        for key, body in items:
            lines.extend(block(group, key, body))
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
        for _, key, body in items:
            lines.extend(block(group, key, body))
    if not windows:
        lines.extend(["_No ranking available yet._", ""])
    lines.extend(footer(site_link, group != "Open Source", "../docs/methodology.md"))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Root README and its data-driven charts
# ---------------------------------------------------------------------------

HOME_LIMITS = {"Open Source": 10, "Models": 5, "Apps": 5}
HOME_DEKS = {
    "Open Source": "AI projects gaining the most GitHub stars in the latest daily snapshot.",
    "Models": "Models with the most token usage on OpenRouter.",
    "Apps": "Apps with the most token usage on OpenRouter.",
}
EDITION_ICONS = {period: f"assets/icons/{period}.svg" for period in PERIOD_TITLES}
STANDING_ICONS = {key: f"assets/icons/{key}.svg" for key in STANDING_TITLES}
STANDING_NOTES = {
    "projects": "Rising this week and the most-starred AI projects.",
    "models": "Usage by category for the day, week and month, plus ratings.",
    "apps": "Most-used and rising apps by category for the day, week and month.",
}
BADGE_COLOR = "6366f1"
CHART_FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
SHORT_MONTHS = tuple(month[:3] for month in MONTHS)
ROW = re.compile(r"^\|\s*(\d+)\s*\|(.*)\|([^|]*)\|\s*$")
PROJECT_PAGE = re.compile(r"https://airanks\.app/repo/([^?#)\s\"']+)(?:\?[^#)\s\"']*)?")


def to_github(text):
    """On the root page, send project links to the project itself on GitHub."""
    return PROJECT_PAGE.sub(lambda match: f"https://github.com/{match[1]}", text or "")
DATES = re.compile(r"\d{4}-\d{2}-\d{2}")


def esc(value):
    return html.escape(str(value), quote=True)


def preview(text, rows=HOME_ROWS):
    lines = tidy(text).splitlines()
    title = next((line[4:] for line in lines if line.startswith("### ")), "")
    return title, [line for line in lines if line.startswith("|")][:rows + 2]


def parse_rows(text):
    """Read (name, link, value) rows back out of a rendered board table."""
    rows = []
    for line in (text or "").splitlines():
        match = ROW.match(line)
        if not match:
            continue
        name = match[2].split("<br>")[0].strip().strip("*").strip()
        link = re.fullmatch(r"\[(.+?)\]\((\S+?)\)", name)
        name, target = (link[1], link[2]) if link else (name, None)
        rows.append((html.unescape(name), target, html.unescape(match[3].strip())))
    return rows


def number(value):
    digits = re.sub(r"[^\d]", "", value or "")
    if not digits:
        return None
    return -int(digits) if value.strip().startswith("-") else int(digits)


def board_window(text):
    match = re.search(r"Data: (.+?)\s*(?:·|</sub>|$)", text or "", re.M)
    return match[1].strip() if match else None


def window_end(window):
    found = DATES.findall(window or "")
    return found[-1] if found else None


def day_label(day):
    if not DATES.fullmatch(day) or not 1 <= int(day[5:7]) <= 12:
        return day
    return f"{SHORT_MONTHS[int(day[5:7]) - 1]} {int(day[8:10])}"


def badge(label, message):
    def encode(text):
        return quote(text.replace("-", "--").replace("_", "__"), safe="")
    return f"https://img.shields.io/badge/{encode(label)}-{encode(message)}-{BADGE_COLOR}?style=for-the-badge"


def short_name(name, limit=34):
    return name if len(name) <= limit else name[:limit - 1] + "…"


def svg(width, height, title, body):
    style = (f"text{{font-family:{CHART_FONT};fill:#1f2328}}.muted{{fill:#59636e}}"
             ".track{fill:#eef0f4}.ring{fill:none;stroke:#d1d9e0}"
             "@media (prefers-color-scheme:dark){text{fill:#e6edf3}.muted{fill:#9198a1}"
             ".track{fill:#21262d}.ring{stroke:#3d444d}}")
    gradient = ('<defs><linearGradient id="bar" x1="0" x2="1"><stop offset="0" stop-color="#6366f1"/>'
                '<stop offset="1" stop-color="#22d3ee"/></linearGradient></defs>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">'
            f"<title>{esc(title)}</title><style>{style}</style>{gradient}{''.join(body)}</svg>\n")


def render_rising_chart(date, board, limit=10):
    """Horizontal bars of one day's stars gained, read from a daily Open Source/repos board."""
    rows = [(name, number(value)) for name, _, value in parse_rows(board)][:limit]
    rows = [(name, value) for name, value in rows if value and value > 0]
    if not rows:
        return ""
    width, left, right, top, step = 880, 300, 92, 70, 30
    span = width - left - right
    peak = max(value for _, value in rows)
    body = ['<text x="0" y="24" font-size="18" font-weight="600">Stars gained in one day</text>',
            f'<text x="0" y="46" font-size="12" class="muted">Top {len(rows)} projects · Data: {esc(date)}</text>']
    for index, (name, value) in enumerate(rows):
        y = top + index * step
        bar = max(6, round(span * value / peak))
        body += [f'<text x="0" y="{y + 15}" font-size="12" class="muted">{index + 1}</text>',
                 f'<text x="{left - 14}" y="{y + 15}" font-size="13" text-anchor="end">{esc(short_name(name))}</text>',
                 f'<rect x="{left}" y="{y + 3}" width="{span}" height="16" rx="8" class="track"/>',
                 f'<rect x="{left}" y="{y + 3}" width="{bar}" height="16" rx="8" fill="url(#bar)"/>',
                 f'<text x="{width}" y="{y + 15}" font-size="13" font-weight="600" text-anchor="end">+{value:,}</text>']
    return svg(width, top + step * len(rows) + 10, f"Stars gained on {date}", body)


def render_momentum_chart(boards, limit=8, days=7):
    """Dot matrix of the projects that made the daily top list most often.

    boards is a list of (date, Open Source/repos board text) from daily editions. A dot is
    drawn only where that day's board lists the project, sized by its stars gained.
    """
    recent = sorted({date: text for date, text in boards if text}.items())[-days:]
    if len(recent) < 2:
        return ""
    gains = {}
    for date, text in recent:
        for name, _, value in parse_rows(text):
            amount = number(value)
            if amount and amount > 0:
                gains.setdefault(name, {})[date] = amount
    ranked = sorted(gains.items(), key=lambda item: (-len(item[1]), -sum(item[1].values()), item[0]))[:limit]
    if not ranked:
        return ""
    width, left, right, top, step = 880, 300, 112, 92, 34
    column = (width - left - right) / len(recent)
    peak = max(max(values.values()) for _, values in ranked)
    first, last = recent[0][0], recent[-1][0]
    body = ['<text x="0" y="24" font-size="18" font-weight="600">Staying power</text>',
            f'<text x="0" y="46" font-size="12" class="muted">Stars gained on each day a project made the '
            f'daily list · Data: {esc(first)} to {esc(last)}</text>',
            f'<text x="{width}" y="{top - 22}" font-size="11" class="muted" text-anchor="end">Days listed</text>']
    for index, (date, _) in enumerate(recent):
        x = left + column * (index + 0.5)
        body.append(f'<text x="{x:.1f}" y="{top - 22}" font-size="11" class="muted" text-anchor="middle">'
                    f'{esc(day_label(date))}</text>')
    for row, (name, values) in enumerate(ranked):
        y = top + row * step
        body.append(f'<text x="{left - 14}" y="{y + 4}" font-size="13" text-anchor="end">{esc(short_name(name))}</text>')
        for index, (date, _) in enumerate(recent):
            x = left + column * (index + 0.5)
            if date in values:
                radius = 4 + 9 * (values[date] / peak) ** 0.5
                body.append(f'<circle cx="{x:.1f}" cy="{y}" r="{radius:.1f}" fill="url(#bar)">'
                            f'<title>{esc(name)} · {esc(date)} · +{values[date]:,}</title></circle>')
            else:
                body.append(f'<circle cx="{x:.1f}" cy="{y}" r="3" class="ring"/>')
        body.append(f'<text x="{width}" y="{y + 4}" font-size="13" font-weight="600" text-anchor="end">'
                    f'{len(values)} of {len(recent)}</text>')
    return svg(width, top + step * len(ranked) - 4, f"Daily list appearances, {first} to {last}", body)


def edition_card(period, info, index_link):
    sections = info.get("sections") or {}
    path = esc(info["path"])
    lines = [f'<img src="{EDITION_ICONS[period]}" width="44" height="44" alt="">',
             f'<h3><a href="{path}">{PERIOD_TITLES[period]} · {esc(info["id"])}</a></h3>']
    projects = sections.get(("Open Source", "repos"), "")
    window = board_window(projects)
    if window and window != info["id"]:
        lines.append(f"<sub>{esc(window)}</sub><br>")
    for rank_number, (name, target, value) in enumerate(parse_rows(to_github(projects))[:3], 1):
        label = f'<a href="{esc(target)}">{esc(name)}</a>' if target else esc(name)
        lines.append(f"{rank_number}. {label} <code>{esc(value)}</code><br>")
    for group, label in (("Models", "Top model"), ("Apps", "Top app")):
        rows = parse_rows(sections.get((group, "usage"), ""))
        if rows:
            lines.append(f"<sub>{label}</sub> <b>{esc(rows[0][0])}</b> <code>{esc(rows[0][2])}</code><br>")
    if index_link:
        lines.append(f'<br><a href="{esc(index_link)}">All {period} editions →</a>')
    return "\n".join(lines)


def card_table(cards):
    width = f"{100 // max(len(cards), 1)}%"
    # No blank lines inside cells: the card is raw HTML and must not be re-read as Markdown.
    cells = [f'<td width="{width}" valign="top">\n{card}\n</td>' for card in cards]
    return ["<table>", "<tr>", *cells, "</tr>", "</table>", ""]


def fresher(group, date, editions):
    """Point to a weekly or monthly board whose data is newer than the daily preview."""
    best = None
    for period in ("weekly", "monthly"):
        info = editions.get(period) or {}
        window = board_window((info.get("sections") or {}).get((group, "usage"), ""))
        end = window_end(window)
        if end and end > (date or "") and (not best or end > best[0]):
            best = (end, period, info, window)
    if not best:
        return None
    _, period, info, window = best
    return (f"Newer {period} data ({window}): "
            f"[{PERIOD_TITLES[period]} {info['id']}]({info['path']}#{anchor(group)})")


def render_home(previews, links, site_link, editions=None, charts=None):
    editions = {period: info for period, info in (editions or {}).items()
                if period in PERIOD_TITLES and info and info.get("path") and info.get("id")}
    charts = charts or {}
    lines = ['<p align="center">',
             '  <img src="assets/banner.svg" alt="AI Rank: rankings for open-source AI, models and apps" width="100%">',
             "</p>", ""]
    badges = [f'<a href="{esc(info["path"])}"><img alt="Latest {period} edition {esc(info["id"])}" '
              f'src="{badge(PERIOD_TITLES[period], info["id"])}"></a>' for period, info in editions.items()]
    if badges:
        lines.extend(['<p align="center">', *(f"  {item}" for item in badges), "</p>", ""])
    nav = [f'<a href="#{anchor(group)}">{group}</a>' for group in GROUPS]
    if editions or any(key in PERIOD_TITLES for key in links):
        nav.append('<a href="#editions">Editions</a>')
    if any(key in STANDING_TITLES for key in links):
        nav.append('<a href="#standings">Standings</a>')
    lines.extend([f'<p align="center"><b>{" · ".join(nav)}</b></p>', "",
                  "Which open-source AI projects are taking off, and which models and apps people actually use. "
                  "Rankings are published here as dated Markdown editions, so today's movers, last week and "
                  "last month sit side by side in plain files you can browse, link and compare.", "",
                  "<sub>⭐ Star the repository to keep the rankings one click away.</sub>", ""])

    usage = False
    for group in GROUPS:
        lines.extend([f"## {group}", "", HOME_DEKS[group], ""])
        item = previews.get(group) or {}
        text = item.get("text") or ""
        if group == "Open Source" and charts.get("rising"):
            lines.extend([f'<img src="{esc(charts["rising"])}" alt="Bar chart of stars gained by the top projects" width="100%">', ""])
        if not text.strip():
            lines.extend(["_No ranking available yet._", ""])
            continue
        usage = usage or group != "Open Source"
        text = to_github(text)
        if not text.lstrip().startswith("### "):
            # A previously rendered home section, kept with its own Data line; the root's
            # only site link lives in the footer, so older site links are dropped here.
            body = [line for line in text.strip().splitlines() if "airanks.app" not in line]
        else:
            title, table = preview(text, HOME_LIMITS[group])
            date = item["date"]
            label = f"{title} · " if title else ""
            body = [f"<sub>{label}Data: {date}</sub>", "", *table]
        lines.extend([f"<!-- board: {group}/{HOME_KEYS[group]} -->", *body, "<!-- end board -->", ""])
        more = []
        if item.get("archive"):
            more.append(f"**[Read the full {item['date']} edition →]({item['archive']})**")
        if group == "Open Source" and "projects" in links:
            more.append(f"[Rising this week]({links['projects']})")
        elif group != "Open Source" and group.lower() in links:
            more.append(f"[All {group.lower()} standings]({links[group.lower()]})")
        newer = fresher(group, item.get("date"), editions)
        if newer:
            more.append(newer)
        if more:
            lines.extend([" · ".join(more), ""])
        if group == "Open Source" and charts.get("momentum"):
            lines.extend([f'<img src="{esc(charts["momentum"])}" alt="Dot matrix of projects that made the daily list most often" width="100%">', ""])

    if editions or any(key in PERIOD_TITLES for key in links):
        lines.extend(["## Editions", "",
                      "Each edition is a dated Markdown file. Daily follows the open-source snapshots, "
                      "weekly runs Monday to Sunday, and monthly covers the calendar month.", ""])
        if editions:
            lines.extend(card_table([edition_card(period, info, links.get(period))
                                     for period, info in editions.items()]))
        else:
            lines.extend([" · ".join(f"[{PERIOD_TITLES[key]}]({target})" for key, target in links.items()
                                     if key in PERIOD_TITLES), ""])

    standings = [(key, target) for key, target in links.items() if key in STANDING_TITLES]
    if standings:
        lines.extend(["## Standings", "", "The full current tables, updated whenever new data is published.", ""])
        lines.extend(card_table([
            f'<img src="{STANDING_ICONS[key]}" width="44" height="44" alt="">\n'
            f'<h3><a href="{esc(target)}">{STANDING_TITLES[key]}</a></h3>\n{esc(STANDING_NOTES[key])}'
            for key, target in standings]))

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
