#!/usr/bin/env python3
"""Daily random commit and push runner for configured Git repositories."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_CONFIG = "/etc/git-pusher/config.json"
DEFAULT_NOTIFY_URL = "http://185.58.204.104:2005/notify"


@dataclass(frozen=True)
class RepoConfig:
    name: str
    url: str
    branch: str
    max_daily_events: int
    marker_file: str


@dataclass(frozen=True)
class Config:
    workdir: Path
    active_from: dt.time
    active_to: dt.time
    timezone: ZoneInfo
    min_interval: dt.timedelta
    notify_url: str
    notify_token_env: str
    notify_source: str
    author_name: str | None
    author_email: str | None
    repos: list[RepoConfig]


@dataclass
class RunSummary:
    planned: dict[str, int]
    completed: dict[str, int]
    errors: list[str]
    final_report_at: dt.datetime | None = None

    @property
    def total_planned(self) -> int:
        return sum(self.planned.values())

    @property
    def total_completed(self) -> int:
        return sum(self.completed.values())

    @property
    def ok(self) -> bool:
        return not self.errors


def run(command: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    completed = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if completed.returncode != 0:
        command_text = " ".join(command)
        raise RuntimeError(f"{command_text} failed with code {completed.returncode}\n{completed.stdout}")
    return completed.stdout.strip()


def parse_time(value: str) -> dt.time:
    try:
        return dt.datetime.strptime(value, "%H:%M").time()
    except ValueError as exc:
        raise ValueError(f"Invalid time '{value}', expected HH:MM") from exc


def parse_timezone(value: str) -> ZoneInfo:
    try:
        return ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown timezone '{value}'") from exc


def load_config(path: Path) -> Config:
    data = json.loads(path.read_text(encoding="utf-8"))
    default_max = int(data.get("max_daily_events", 10))
    default_marker = data.get("marker_file", ".activity-log.jsonl")
    min_interval_minutes = int(data.get("min_interval_minutes", 20))
    if min_interval_minutes < 0:
        raise ValueError("min_interval_minutes must be 0 or greater")

    repos = [
        RepoConfig(
            name=str(item["name"]),
            url=str(item["url"]),
            branch=str(item.get("branch", "main")),
            max_daily_events=int(item.get("max_daily_events", default_max)),
            marker_file=str(item.get("marker_file", default_marker)),
        )
        for item in data.get("repos", [])
    ]
    if not repos:
        raise ValueError("Config must contain at least one repo")

    return Config(
        workdir=Path(data.get("workdir", "/var/lib/git-pusher/repos")).expanduser(),
        active_from=parse_time(str(data.get("active_from", "09:00"))),
        active_to=parse_time(str(data.get("active_to", "23:00"))),
        timezone=parse_timezone(str(data.get("timezone", "Europe/Moscow"))),
        min_interval=dt.timedelta(minutes=min_interval_minutes),
        notify_url=str(data.get("notify_url", DEFAULT_NOTIFY_URL)),
        notify_token_env=str(data.get("notify_token_env", "NOTIFY_API_TOKEN")),
        notify_source=str(data.get("notify_source", "git-pusher")),
        author_name=data.get("author_name"),
        author_email=data.get("author_email"),
        repos=repos,
    )


def git_env(config: Config) -> dict[str, str]:
    env = os.environ.copy()
    if config.author_name:
        env["GIT_AUTHOR_NAME"] = config.author_name
        env["GIT_COMMITTER_NAME"] = config.author_name
    if config.author_email:
        env["GIT_AUTHOR_EMAIL"] = config.author_email
        env["GIT_COMMITTER_EMAIL"] = config.author_email
    return env


def repo_path(config: Config, repo: RepoConfig) -> Path:
    safe_name = repo.name.replace("/", "_").replace(" ", "_")
    return config.workdir / safe_name


def ensure_repo(config: Config, repo: RepoConfig) -> Path:
    path = repo_path(config, repo)
    config.workdir.mkdir(parents=True, exist_ok=True)

    if not path.exists():
        run(["git", "clone", "--branch", repo.branch, repo.url, str(path)])
    else:
        run(["git", "fetch", "origin"], cwd=path)

    current_branch = run(["git", "branch", "--show-current"], cwd=path)
    if current_branch != repo.branch:
        run(["git", "checkout", repo.branch], cwd=path)

    run(["git", "pull", "--ff-only", "origin", repo.branch], cwd=path)
    return path


def append_marker(repo_dir: Path, repo: RepoConfig, event_id: int) -> Path:
    marker = repo_dir / repo.marker_file
    marker.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    entry = {
        "repo": repo.name,
        "event": event_id,
        "created_at": now,
        "nonce": f"{random.getrandbits(64):016x}",
    }
    with marker.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return marker


def commit_and_push(config: Config, repo: RepoConfig, event_id: int) -> None:
    env = git_env(config)
    path = ensure_repo(config, repo)
    marker = append_marker(path, repo, event_id)
    rel_marker = marker.relative_to(path)

    run(["git", "add", str(rel_marker)], cwd=path, env=env)
    status = run(["git", "status", "--porcelain"], cwd=path, env=env)
    if not status:
        print(f"{repo.name}: nothing to commit")
        return

    run_date = dt.datetime.now(config.timezone).date().isoformat()
    message = f"chore: daily activity {run_date} #{event_id}"
    run(["git", "commit", "-m", message], cwd=path, env=env)
    run(["git", "push", "origin", repo.branch], cwd=path, env=env)
    print(f"{repo.name}: committed and pushed event {event_id}")


def today_at(value: dt.time, timezone: ZoneInfo) -> dt.datetime:
    now = dt.datetime.now(timezone)
    return dt.datetime.combine(now.date(), value, tzinfo=timezone)


def schedule_times(config: Config, total_events: int) -> list[dt.datetime]:
    if total_events <= 0:
        return []

    start = today_at(config.active_from, config.timezone)
    end = today_at(config.active_to, config.timezone)
    if end <= start:
        end += dt.timedelta(days=1)

    now = dt.datetime.now(config.timezone)
    start = max(start, now)
    if end <= start:
        return [now for _ in range(total_events)]

    window_seconds = int((end - start).total_seconds())
    min_gap_seconds = int(config.min_interval.total_seconds())
    required_gap_seconds = min_gap_seconds * (total_events - 1)
    if required_gap_seconds > window_seconds:
        max_events = max(1, window_seconds // min_gap_seconds + 1) if min_gap_seconds else total_events
        total_events = min(total_events, max_events)
        required_gap_seconds = min_gap_seconds * (total_events - 1)

    random_window = max(0, window_seconds - required_gap_seconds)
    offsets = sorted(random.randint(0, random_window) for _ in range(total_events))
    offsets = [offset + index * min_gap_seconds for index, offset in enumerate(offsets)]
    return [start + dt.timedelta(seconds=offset) for offset in offsets]


def build_plan(config: Config) -> list[tuple[dt.datetime, RepoConfig, int]]:
    events: list[tuple[dt.datetime, RepoConfig, int]] = []
    for repo in config.repos:
        count = random.randint(0, repo.max_daily_events)
        for event_id, when in enumerate(schedule_times(config, count), start=1):
            events.append((when, repo, event_id))
    random.shuffle(events)
    return sorted(events, key=lambda item: item[0])


def format_repo_counts(counts: dict[str, int]) -> str:
    if not counts:
        return "none"
    return ", ".join(f"{repo}: {count}" for repo, count in sorted(counts.items()))


def format_report_time(value: dt.datetime | None) -> str:
    if value is None:
        return "unknown"
    return value.isoformat(timespec="minutes")


def plan_notification_payload(config: Config, summary: RunSummary) -> dict[str, str]:
    run_date = dt.datetime.now(config.timezone).date().isoformat()
    return {
        "type": "info",
        "title": "Git pusher plan",
        "message": (
            f"Date: {run_date}. Planned commit pushes: {summary.total_planned}. "
            f"By repo: {format_repo_counts(summary.planned)}. "
            f"Final report expected at: {format_report_time(summary.final_report_at)}."
        ),
        "source": config.notify_source,
    }


def notification_payload(config: Config, summary: RunSummary) -> dict[str, str]:
    run_date = dt.datetime.now(config.timezone).date().isoformat()
    if summary.ok:
        return {
            "type": "info",
            "title": "Git commits done",
            "message": (
                f"Date: {run_date}. Completed {summary.total_completed} of {summary.total_planned} planned "
                f"commit pushes. By repo: {format_repo_counts(summary.completed)}. "
                f"Final report sent at: {dt.datetime.now(config.timezone).isoformat(timespec='minutes')}."
            ),
            "source": config.notify_source,
        }

    return {
        "type": "critical",
        "title": "Git pusher error",
        "message": (
            f"Date: {run_date}. Completed {summary.total_completed} of {summary.total_planned} planned "
            f"commit pushes. By repo: {format_repo_counts(summary.completed)}. "
            f"Errors: {'; '.join(summary.errors[:3])}."
        ),
        "source": config.notify_source,
    }


def send_notification(config: Config, payload: dict[str, str]) -> None:
    token = os.environ.get(config.notify_token_env)
    if not token:
        print(f"notification skipped: {config.notify_token_env} is not set")
        return

    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        config.notify_url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
        print(f"notification sent: {payload['type']} {payload['title']}")
    except urllib.error.URLError as exc:
        print(f"notification failed: {exc}", file=sys.stderr)


def sleep_until(when: dt.datetime) -> None:
    seconds = (when - dt.datetime.now(when.tzinfo)).total_seconds()
    if seconds > 0:
        print(f"sleeping {int(seconds)}s until {when.isoformat(timespec='seconds')}")
        time.sleep(seconds)


def run_once(config: Config, sleep_schedule: bool) -> RunSummary:
    plan = build_plan(config)
    final_report_at = plan[-1][0] if plan and sleep_schedule else dt.datetime.now(config.timezone)
    summary = RunSummary(
        planned={repo.name: 0 for repo in config.repos},
        completed={repo.name: 0 for repo in config.repos},
        errors=[],
        final_report_at=final_report_at,
    )
    for _, repo, _ in plan:
        summary.planned[repo.name] += 1

    send_notification(config, plan_notification_payload(config, summary))

    if not plan:
        print("selected 0 events for today")
        return summary

    print(f"selected {len(plan)} event(s) for today")
    for when, repo, event_id in plan:
        if sleep_schedule:
            sleep_until(when)
        print(f"{repo.name}: running event {event_id} scheduled at {when.isoformat(timespec='seconds')}")
        try:
            commit_and_push(config, repo, event_id)
            summary.completed[repo.name] += 1
        except Exception as exc:
            message = f"{repo.name} event {event_id}: {exc}"
            summary.errors.append(message)
            print(f"error: {message}", file=sys.stderr)
            break
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=DEFAULT_CONFIG, help=f"Config path, default: {DEFAULT_CONFIG}")
    parser.add_argument(
        "--no-sleep",
        action="store_true",
        help="Run today's randomly selected events immediately instead of spreading them over active hours.",
    )
    parser.add_argument("--seed", type=int, help="Optional random seed for deterministic test runs.")
    args = parser.parse_args(argv)

    try:
        if args.seed is not None:
            random.seed(args.seed)
        config = load_config(Path(args.config))
        summary = run_once(config, sleep_schedule=not args.no_sleep)
        send_notification(config, notification_payload(config, summary))
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
