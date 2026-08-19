"""Render Jinja2 Markdown templates for print."""

from __future__ import annotations

from datetime import date as _date, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from .state import load_practices, load_promises, read_version

# Generic competitive-framing message. The mechanism is "render a
# different framing line when the per-account competitor state matches a
# trigger set"; the actual sentence is the rep's call.
COMPLEMENTARY_FRAME = (
    "Position our product alongside the incumbent — different decisions "
    "at different timepoints. Complementary, not competitive."
)

COMPETITOR_TRIGGER_STATES = {"competitor_a_dom", "mixed"}


def _templates_dir(root: Path | None = None) -> Path:
    return (root or Path.cwd()) / "templates"


def _env(root: Path | None = None) -> Environment:
    return Environment(
        loader=FileSystemLoader(str(_templates_dir(root))),
        autoescape=select_autoescape(disabled_extensions=("j2",), default=False),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _find_practice(practice_id: str, root: Path | None = None) -> dict | None:
    for p in load_practices(root):
        if p.get("practice_id") == practice_id:
            return p
    return None


def _open_promises_for(practice_id: str, root: Path | None = None) -> list[dict]:
    return [
        pr for pr in load_promises(root)
        if pr.get("practice_id") == practice_id and pr.get("status") == "open"
    ]


def render_brief(practice_id: str, root: Path | None = None) -> str:
    practice = _find_practice(practice_id, root)
    if practice is None:
        raise KeyError(f"no practice with id {practice_id!r}")
    env = _env(root)
    tpl = env.get_template("pre_call_brief.md.j2")
    needs_frame = practice.get("competitor_state") in COMPETITOR_TRIGGER_STATES
    return tpl.render(
        practice=practice,
        open_promises=_open_promises_for(practice_id, root),
        complementary_frame=COMPLEMENTARY_FRAME,
        needs_complementary_frame=needs_frame,
        generated_at=datetime.now().isoformat(timespec="minutes"),
        version=read_version(root),
    )


def render_daily_card(target_date: _date, visits: list[dict], root: Path | None = None) -> str:
    env = _env(root)
    tpl = env.get_template("daily_capture_card.md.j2")
    return tpl.render(
        target_date=target_date.isoformat(),
        day_name=target_date.strftime("%A"),
        visits=visits,
        capacity=6,
        generated_at=datetime.now().isoformat(timespec="minutes"),
    )


def render_promise_log(root: Path | None = None) -> str:
    env = _env(root)
    tpl = env.get_template("promise_log.md.j2")
    promises = load_promises(root)
    open_p = [p for p in promises if p.get("status") == "open"]
    done_p = [p for p in promises if p.get("status") == "kept"]
    renegotiated = [p for p in promises if p.get("status") == "renegotiated"]
    return tpl.render(
        open_promises=open_p,
        kept_promises=done_p,
        renegotiated_promises=renegotiated,
        generated_at=datetime.now().isoformat(timespec="minutes"),
    )


def render_weekly_cluster_map(
    cluster: str,
    start_date: _date,
    week_plan_md: str,
    tier_a_practices: list[dict],
    rad_onc_day: str,
    async_queue: list[dict],
    root: Path | None = None,
) -> str:
    env = _env(root)
    tpl = env.get_template("weekly_cluster_map.md.j2")
    return tpl.render(
        cluster=cluster,
        start_date=start_date.isoformat(),
        week_plan_md=week_plan_md,
        tier_a_practices=tier_a_practices,
        rad_onc_day=rad_onc_day,
        async_queue=async_queue,
        generated_at=datetime.now().isoformat(timespec="minutes"),
    )


def visits_for_date(target_date: _date, root: Path | None = None) -> list[dict]:
    """Return practices with next_committed_visit == target_date.

    Until the promise log is populated the card will be blank — that's
    expected for the first week.
    """
    iso = target_date.isoformat()
    return [
        p for p in load_practices(root)
        if p.get("next_committed_visit") == iso
    ]
