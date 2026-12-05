#!/usr/bin/env python3
"""Publish AI Rank's dated Markdown editions from its public APIs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from functools import cache, partial
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from board_icons import IconStore
from presentation import (
    image_paths, render_board, render_edition, render_home, render_index,
    render_momentum_chart, render_rising_chart, render_standings, render_usage_chart,
)

SITE = "https://airanks.app"
GROUPS = ("Open Source", "Models", "Apps")
PERIODS = ("daily", "weekly", "monthly")
MODEL_CATEGORIES = ("text", "image", "embeddings", "rerank", "video", "speech", "transcription", "batch")
RATING_CATEGORIES = ("overall", "coding", "chinese", "math", "creative_writing", "instruction_following", "multi_turn")
APP_CATEGORIES = ("all", "coding", "creative", "productivity", "entertainment")
PROJECT_LIMIT = {"daily": 20, "weekly": 30, "monthly": 50}
WARNINGS = []
STALE = []


def url(path, **params):
    return f"{SITE}{path}" + (f"?{urlencode(params)}" if params else "")


def inbound(path, placement, **params):
    return url(path, **params, utm_source="github", utm_medium="referral",
               utm_campaign="airank", utm_content=placement)


@cache
def api(path, **params):
    endpoint = url(f"/api/v1/{path}", **params)
    try:
        raw = subprocess.check_output(
            ["curl", "--fail", "--silent", "--show-error", "--compressed",
             "--max-time", "15", "--retry", "2", "--retry-max-time", "20", endpoint],
            stderr=subprocess.DEVNULL,
        )
        return json.loads(raw)
    except (subprocess.CalledProcessError, ValueError):
        WARNINGS.append(f"Unavailable: {path}?{urlencode(params)}")
        return {}


def repo_link(name):
    return inbound(f"/repo/{quote(name, safe='/')}", "project_detail")


def usage(group, rows, start, end, period, *, category=None, sort=None, board=render_board):
    params = {"period": period}
    if category:
        params["category"] = category
    if sort:
        params["sort"] = sort
    title = "Rising" if sort == "trending" else "Most used"
    if category and category not in ("all", "text"):
        title += f" · {category.replace('_', ' ').title()}"
    metric = ("Tokens", "tokens")
    if group == "models" and category not in (None, "text", "batch"):
        metric = ("Requests", "value")
    return board(title, inbound(f"/{group}", f"{period}_{group}", **params), rows, "name",
                 metric, 10 if sort == "trending" else 20,
                 window=start if start == end else f"{start} to {end}")


def daily(snapshot, include_secondary, board):
    result = {group: {} for group in GROUPS}
    for endpoint, title, name, field, label, size, path in (
        ("repos", "Rising today", "repo", "star_1d", "Stars gained", 20, "/open-source"),
        ("devs", "Developers", "User", "Weighted contributions", "Weighted contributions", 10, "/open-source/developers"),
        ("bots", "Bots", "login", "weighted_contributions", "Weighted contributions", 10, "/open-source/bots"),
    ):
        if not include_secondary and endpoint != "repos":
            continue
        rows = api(endpoint, date=snapshot, limit=size).get("data")
        value = board(title, inbound(path, f"daily_{endpoint}"), rows, name, (label, field), size,
                      detail=repo_link if endpoint == "repos" else None, window=snapshot)
        if value:
            result["Open Source"][endpoint] = value
    if include_secondary:
        for location in ("countries", "cities"):
            rows = api(f"locations/{location}", date=snapshot).get("data") or []
            for field, title in (("total_repos", "Projects"), ("total_stars", "Stars"), ("total_devs", "Developers")):
                link = inbound("/open-source", f"daily_{location}_{field}", tab="regions", region=location, metric=field)
                ranked = sorted(rows, key=lambda row: row[field], reverse=True)
                item = board(f"{location.title()} · {title}", link, ranked, "name", (title, field), 10)
                if item:
                    result["Open Source"][f"{location}-{field.replace('_', '-')}"] = item
    ecosystem = api("insights", date=snapshot).get("ecosystem") or {}
    for group, naming, field in (("Models", "models", "top"), ("Apps", "apps", "most_used")):
        data = ecosystem.get(naming) or {}
        if data.get("start_date") == data.get("end_date") == snapshot:
            result[group]["usage"] = usage(naming, data.get(field), snapshot, snapshot, "day", board=board)
    return result


def period_boards(cadence, start, end, descriptions, board):
    entries = api("insights", cadence=cadence, period=start).get("report") or {}
    report = entries.get("en") or {}
    if report.get("start") != start or report.get("end") != end:
        return {}
    rankings = entries.get("rankings") or {}
    period = {"weekly": "week", "monthly": "month"}[cadence]
    date_range = f"{start} to {end}"
    projects = [dict(row, description=descriptions.get(row["repo"].lower(), ""))
                for row in (rankings.get("repos") or [])]
    project = board("Projects", inbound(f"/insights/{cadence}", cadence + "_projects", period=start),
                    projects, "repo", ("Stars gained", "gain"), PROJECT_LIMIT[cadence],
                    detail=repo_link, window=date_range)
    result = {"Open Source": {"repos": project}} if project else {}
    coverage = report.get("coverage") or {}
    if project and coverage.get("observed") != coverage.get("days"):
        result["Open Source"]["repos"] += f"\nSnapshot coverage: {coverage.get('observed')} of {coverage.get('days')} days.\n"
    for group, naming, field in (("Models", "models", "top"), ("Apps", "apps", "most_used")):
        ranked = rankings.get(naming) or {}
        a, b = ranked.get("start_date"), ranked.get("end_date")
        if a and b and ranked.get(field):
            result[group] = {"usage": usage(naming, ranked[field], a, b, period, board=board)}
    return result


def edition_id(period, start):
    if period == "weekly":
        year, week, _ = date.fromisoformat(start).isocalendar()
        return f"{year}-W{week:02}"
    return start[:7] if period == "monthly" else start


def write(root, path, content):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_text() != content:
        target.write_text(content)


def read_sections(path):
    if not path.exists():
        return {}
    return {(group, key): image_paths(body) for group, key, body in re.findall(
        r"<!-- board: ([^/\n]+)/([\w-]+) -->\n(.*?)<!-- end board -->", path.read_text(), re.S)}


def edition(root, period, start, changes):
    identifier = edition_id(period, start)
    path = Path(period) / identifier[:4] / f"{identifier}.md"
    sections = read_sections(root / path)
    sections.update({(group, key): body for group, boards in changes.items()
                     for key, body in boards.items() if body})
    if not sections:
        return
    write(root, path, render_edition(identifier, period, sections, inbound("/", period + "_footer")))


def website_usage(board):
    specs = [("Models", "models/openrouter", {"category": category})
             for category in MODEL_CATEGORIES]
    specs += [("Apps", "apps/openrouter", {"category": category, "sort": sort})
              for category in APP_CATEGORIES for sort in ("popular", "trending")]
    requests = [(period, group, endpoint, params) for period in ("day", "week", "month")
                for group, endpoint, params in specs]

    def load(request):
        period, group, endpoint, params = request
        data = api(endpoint, period=period, **params)
        source = data.get("source") or {}
        start, end, rows = source.get("start_date"), source.get("end_date"), data.get("entries")
        if not start or not end or not rows:
            return None
        key = "-".join(params.values())
        text = usage(group.lower(), rows, start, end, period, board=board, **params)
        return group, period, key, start, end, text

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [item for item in pool.map(load, requests) if item]


def matching_site_usage(start, end, result, current, period):
    for group, window, key, observed_start, observed_end, text in current:
        if window == period and (observed_start, observed_end) == (start, end):
            primary = (group == "Models" and key == "text") or (group == "Apps" and key == "all-popular")
            result[group]["usage" if primary else key] = text


def latest_usage(period="day", board=render_board):
    result = {}
    for group, endpoint, path, extras in (
        ("Models", "models/openrouter", "/models", {"category": "text"}),
        ("Apps", "apps/openrouter", "/apps", {"sort": "popular", "category": "all"}),
    ):
        data = api(endpoint, period=period, **extras)
        source = data.get("source") or {}
        start, end = source.get("start_date"), source.get("end_date")
        if start and end and data.get("entries"):
            result[group] = (end, usage(path[1:], data["entries"], start, end, period, board=board, **extras))
    return result


def project_rows(snapshot):
    first = api("repos", date=snapshot, page=1, limit=200)
    if not first.get("data"):
        return []
    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(lambda page: api("repos", date=snapshot, page=page, limit=200),
                                range(2, first["pages"] + 1)))
    rows = [row for batch in [first, *batches] for row in (batch.get("data") or [])]
    if len({row["repo"] for row in rows}) != first["total"]:
        WARNINGS.append(f"Incomplete project standings for {snapshot}")
        return []
    return rows


def project_descriptions(rows):
    return {row["repo"].lower(): row.get("description", "") for row in rows}


def project_standings(root, snapshot, rows, board):
    if not rows:
        return
    sections = {}
    for title, field, metric, limit in (("Rising this week", "star_7d", "Stars gained", 30),
                                        ("Most stars", "stars", "Stars", 50)):
        ranked = sorted((row for row in rows if row.get(field) is not None),
                        key=lambda row: row[field], reverse=True)
        sections[("Open Source", field.replace("_", "-"))] = board(
            title, inbound("/open-source", "projects_" + field, sort=field), ranked, "repo",
            (metric, field), limit, detail=repo_link, window=snapshot)
    standings(root, "rankings/projects.md", "Open Source", sections)


def standings(root, path, group, sections):
    placement = f"{Path(path).stem}_standings"
    write(root, path, render_standings(group, sections, inbound("/", placement)))


def usage_standings(root, current, board):
    for group in ("Models", "Apps"):
        path = f"rankings/{group.lower()}.md"
        sections = read_sections(root / path)
        for board_group, window, key, _, _, text in current:
            if group == board_group:
                sections[(group, f"{window}-{key}")] = text
        if group == "Models":
            rated_standings(sections, board)
        if sections:
            standings(root, path, group, sections)


def rated_standings(sections, board):
    for category in RATING_CATEGORIES:
        data = api("models", category=category)
        dated = (data.get("source") or {}).get("publish_date")
        if not dated:
            continue
        title = "Top rated" if category == "overall" else category.replace("_", " ").title()
        entries = [dict(row, rating=round(row["rating"])) for row in (data.get("entries") or [])]
        value = board(title, inbound("/models/top-rated", f"models_rated_{category}", category=category),
                      entries, "name", ("Rating", "rating"), 20 if category == "overall" else 10, window=dated)
        if value:
            sections[("Models", "rated-" + category.replace("_", "-"))] = value


def homepage(root, usage_boards):
    links, editions, latest_editions = {}, {}, {}
    for period in PERIODS:
        paths = sorted((root / period).glob("[0-9][0-9][0-9][0-9]/*.md"), reverse=True)
        editions[period] = paths
        if paths:
            links[period] = f"{period}/README.md"
            latest_editions[period] = {
                "path": paths[0].relative_to(root).as_posix(),
                "id": paths[0].stem,
                "sections": read_sections(paths[0]),
            }
            entries = [(path.stem, path.relative_to(root / period).as_posix()) for path in paths]
            write(root, f"{period}/README.md", render_index(period, entries))
    yearly_index = root / "yearly/README.md"
    if yearly_index.is_file():
        links["yearly"] = "yearly/README.md"
        yearly = sorted(yearly_index.parent.glob("[0-9][0-9][0-9][0-9].md"), reverse=True)
        if yearly:
            latest_editions["yearly"] = {"path": yearly[0].relative_to(root).as_posix(),
                                        "id": yearly[0].stem}
    if (root / "rankings/projects.md").exists():
        links["projects"] = "rankings/projects.md"
    if (root / "rankings/models.md").exists():
        links["models"] = "rankings/models.md"
    if (root / "rankings/apps.md").exists():
        links["apps"] = "rankings/apps.md"
    if (root / "docs/methodology.md").exists():
        links["methodology"] = "docs/methodology.md"

    current = read_sections(root / "README.md")
    previews = {}
    for group, key in (("Open Source", "repos"), ("Models", "usage"), ("Apps", "usage")):
        best = None
        for file in editions["daily"]:
            content = read_sections(file).get((group, key))
            if content:
                best = (file.stem, content, file.relative_to(root).as_posix())
                break
        if group in usage_boards:
            observed, content = usage_boards[group]
            if not best or observed > best[0]:
                best = (observed, content, None)
        prior = current.get((group, key), "")
        preserved = re.search(r"Data: (\d{4}-\d{2}-\d{2})", prior)
        if preserved and (not best or preserved[1] > best[0]):
            best = (preserved[1], prior, None)
        if best:
            observed, content, archive = best
            previews[group] = {"date": observed, "text": content, "archive": archive}
    charts = {}
    daily_projects = [(path.stem, read_sections(path).get(("Open Source", "repos")))
                      for path in editions["daily"][:7]]
    latest_projects = next(((date, content) for date, content in daily_projects if content), None)
    visualizations = {
        "rising": render_rising_chart(*latest_projects) if latest_projects else "",
        "momentum": render_momentum_chart(daily_projects),
    }
    for group in ("Models", "Apps"):
        item = previews.get(group)
        if item:
            visualizations[group.lower()] = render_usage_chart(group, item["date"], item["text"])
    for name, graphic in visualizations.items():
        if graphic:
            path = f"assets/{name}.svg"
            write(root, path, graphic)
            charts[name] = path
    write(root, "README.md", render_home(previews, links, inbound("/", "readme_hero"),
                                        editions=latest_editions, charts=charts))


def scheduled_year(today):
    return today.year - 1 if (today.month, today.day) == (1, 1) else None


def annual_edition(root, year, dates, board):
    target = Path("yearly") / f"{year}.md"
    if (root / target).is_file():
        return
    start, end = f"{year}-01-01", f"{year}-12-31"
    previous_close = f"{year - 1}-12-31"
    observed = sorted(d for d in dates if start <= d <= end)
    if not observed:
        WARNINGS.append(f"No open-source snapshots for {year}")
        return
    baseline = previous_close if previous_close in dates else observed[0]
    close = observed[-1]
    if baseline >= close:
        WARNINGS.append(f"Yearly {year} needs two distinct project snapshots")
        return

    old, new = project_rows(baseline), project_rows(close)
    if not old or not new:
        WARNINGS.append(f"Cannot publish yearly {year} without both project snapshots")
        return
    starting_stars = {row["repo"].lower(): row["stars"] for row in old}
    ranked = []
    for row in new:
        initial = starting_stars.get(row["repo"].lower())
        created = str(row.get("created_at") or "")[:10]
        if initial is None and baseline < created <= close:
            initial = 0
        if initial is not None and row["stars"] > initial:
            ranked.append(dict(row, gain=row["stars"] - initial))
    ranked.sort(key=lambda row: (-row["gain"], row["repo"].lower()))
    content = board("Open-source projects by net stars gained",
                    inbound("/open-source", "yearly_projects"), ranked, "repo",
                    ("Net stars gained", "gain"), 50, detail=repo_link,
                    window=f"{baseline} to {close}", source_label="Open-source data on AI Rank ↗")
    if not content:
        WARNINGS.append(f"No measurable project gains for yearly {year}")
        return
    notes = [
        f"**Project snapshot coverage:** {baseline} to {close}. Net gains are the difference between "
        "the two snapshots. Projects created during that window start at zero.",
        "The model and app sources currently publish day, week and month windows. "
        "Yearly token rankings require a full-year source.",
    ]
    write(root, target, render_edition(str(year), "yearly", {("Open Source", "repos"): content},
                                       inbound("/", "yearly_footer"), notes))
    paths = sorted((root / "yearly").glob("[0-9][0-9][0-9][0-9].md"), reverse=True)
    write(root, "yearly/README.md", render_index("yearly", [(p.stem, p.name) for p in paths]))


def bounds(cadence, selected):
    if cadence == "weekly":
        begin = selected - timedelta(days=selected.weekday())
        return begin, begin + timedelta(days=6)
    begin = selected.replace(day=1)
    return begin, (begin.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def report_status():
    prefix = "::warning::" if "GITHUB_ACTIONS" in os.environ else "Warning: "
    for warning in STALE + WARNINGS:
        print(prefix + warning, file=sys.stderr)
    return 3 if WARNINGS else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("."))
    parser.add_argument("--date", type=date.fromisoformat, help="Recover the edition containing this date")
    parser.add_argument("--cadence", choices=PERIODS, default="daily")
    parser.add_argument("--sample", action="store_true", help="Generate only the home and one daily sample")
    parser.add_argument("--scheduled", action="store_true", help="Run the daily workflow and publish the yearly edition on January 1")
    args = parser.parse_args()
    if args.scheduled and (args.date or args.sample or args.cadence != "daily"):
        parser.error("--scheduled is only available for a normal daily run")
    year = scheduled_year(datetime.now(ZoneInfo("Asia/Shanghai")).date()) if args.scheduled else None
    icons = IconStore(args.output)
    board = partial(render_board, icon=icons.reference)
    if args.cadence != "daily":
        if not args.date or args.sample:
            parser.error("--cadence weekly or monthly requires --date")
        start, end = (day.isoformat() for day in bounds(args.cadence, args.date))
        snapshots = api("snapshots")
        if not isinstance(snapshots, list) or not snapshots:
            raise SystemExit("No published snapshot index available")
        latest_snapshot = max(row["Date"] for row in snapshots)
        changes = period_boards(args.cadence, start, end, project_descriptions(project_rows(latest_snapshot)), board)
        if not changes:
            raise SystemExit("No published report for the requested period")
        edition(args.output, args.cadence, start, changes)
        homepage(args.output, {})
        icons.save()
        return report_status()
    snapshots = api("snapshots")
    if not isinstance(snapshots, list) or not snapshots:
        raise SystemExit("No published snapshot index available")
    dates = sorted({date.fromisoformat(row["Date"]).isoformat() for row in snapshots}, reverse=True)
    if args.date and args.date.isoformat() not in dates:
        raise SystemExit("No published snapshot for the requested date")
    target_dates = [args.date.isoformat()] if args.date else dates[:1 if args.sample else 7]
    latest = latest_usage(board=board)
    current = website_usage(board) if not args.sample and not args.date else []
    for snapshot in target_dates:
        if not args.sample and not args.date and snapshot != dates[0]:
            existing = read_sections(args.output / "daily" / snapshot[:4] / f"{snapshot}.md")
            if all((group, key) in existing for group, key in
                   (("Open Source", "repos"), ("Open Source", "devs"), ("Open Source", "bots"),
                    ("Models", "usage"), ("Apps", "usage"))):
                continue
        changes = daily(snapshot, include_secondary=True, board=board)
        for group, (day, content) in latest.items():
            if day == snapshot:
                changes[group]["usage"] = content
        if not args.sample and snapshot == dates[0]:
            matching_site_usage(snapshot, snapshot, changes, current, "day")
        edition(args.output, "daily", snapshot, changes)
    if not args.sample and not args.date:
        usage_standings(args.output, current, board)
        rows = project_rows(dates[0])
        project_standings(args.output, dates[0], rows, board)
        descriptions = project_descriptions(rows)
        for cadence in ("weekly", "monthly"):
            frequency = "week" if cadence == "weekly" else "month"
            listed = api("insights", cadence=cadence, limit=3).get("data") or []
            for item in listed:
                en = item["en"]
                start, end = en["start"], en["end"]
                changes = period_boards(cadence, start, end, descriptions, board)
                for group in GROUPS:
                    changes.setdefault(group, {})
                matching_site_usage(start, end, changes, current, frequency)
                edition(args.output, cadence, start, changes)
            latest_date = date.fromisoformat(dates[0])
            today_in_period = (latest_date - timedelta(days=latest_date.weekday()) if cadence == "weekly"
                               else latest_date.replace(day=1))
            last_closed = today_in_period - timedelta(days=1)
            expected = (last_closed - timedelta(days=last_closed.weekday()) if cadence == "weekly"
                        else last_closed.replace(day=1))
            if (latest_date - last_closed).days > 2 and not any(item["en"]["start"] == expected.isoformat() for item in listed):
                STALE.append(f"No {cadence} report for the period starting {expected}")
    if args.date and not (args.output / "daily" / args.date.isoformat()[:4] / f"{args.date}.md").exists():
        raise SystemExit("No ranking data was available for the requested date")
    if not args.sample and not args.date:
        for group, key in (("Models", "models"), ("Apps", "apps")):
            if group not in latest or (date.fromisoformat(dates[0]) - date.fromisoformat(latest[group][0])).days > 2:
                STALE.append(f"No recent daily snapshot for {key} as of {dates[0]}")
    if year is not None:
        annual_edition(args.output, year, dates, board)
    homepage(args.output, latest)
    icons.save()
    return report_status()


if __name__ == "__main__":
    raise SystemExit(main())
