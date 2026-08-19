"""Typer-based CLI entry point for field-os."""

from __future__ import annotations

import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import typer

from .briefs import (
    render_brief,
    render_daily_card,
    render_promise_log,
    visits_for_date,
)
from .build import build_practices
from .discovery import plan_discovery, render_discovery_markdown
from .excel_export import export_excel
from .labels import save_manual_label
from .routing import plan_week, render_week_markdown
from .state import (
    data_dir,
    ensure_dirs,
    load_practices,
    save_json,
    save_practices,
    state_dir,
    write_version,
)

app = typer.Typer(
    add_completion=False,
    help="Field Sales OS CLI — territory operating system for a single rep.",
)


def _repo_root() -> Path:
    """Resolve the repo root.

    If the current working directory contains pyproject.toml assume that's
    the repo root. Otherwise walk up. Fall back to CWD.
    """
    here = Path.cwd().resolve()
    for p in (here, *here.parents):
        if (p / "pyproject.toml").exists():
            return p
    return here


@app.command()
def init() -> None:
    """Scaffold state/ and data/ files. Safe to re-run."""
    root = _repo_root()
    ensure_dirs(root)

    src = root / "territory_zips_source.csv"
    dst = data_dir(root) / "territory_zips.csv"
    if src.exists():
        shutil.copyfile(src, dst)
        typer.echo(f"Copied {src.name} -> {dst.relative_to(root)}")
    else:
        typer.echo(f"WARN: {src} not found; skipping territory copy.")

    # Empty state files (only if they don't exist)
    for fname, default in (
        ("practices.json", []),
        ("touches.json", []),
        ("promises.json", []),
    ):
        p = state_dir(root) / fname
        if not p.exists():
            save_json(p, default)
            typer.echo(f"Created state/{fname}")

    write_version(root=root)
    typer.echo(f"Wrote state/version.json (schema_version=1)")
    typer.echo("Done. Next: `field-os pull-nppes` (15-25 min) then "
               "`field-os build-practices`.")


@app.command("pull-nppes")
def pull_nppes_cmd(force: bool = typer.Option(False, "--force", help="Re-run even if output <7 days old")) -> None:
    """Run the provider-registry pull against the configured zip list.

    Idempotent: skips if data/nppes_raw.csv is <7 days old unless --force.
    Takes 15-25 min live. Live network — never run in tests.
    """
    from .nppes import run_pull  # lazy import; keeps test paths clean

    root = _repo_root()
    raw = data_dir(root) / "nppes_raw.csv"
    summary = data_dir(root) / "providers_summary.csv"
    log_path = root / "pull.log"
    zips_csv = data_dir(root) / "territory_zips.csv"
    if not zips_csv.exists():
        typer.echo(f"ERROR: {zips_csv} missing. Run `field-os init` first.", err=True)
        raise typer.Exit(1)

    if raw.exists() and not force:
        age = datetime.now() - datetime.fromtimestamp(raw.stat().st_mtime)
        if age < timedelta(days=7):
            typer.echo(f"{raw.relative_to(root)} is {age.days} days old; skipping. "
                       "Use --force to re-run.")
            return

    stats = run_pull(zips_csv=zips_csv, out_raw=raw, out_summary=summary, log_path=log_path)
    typer.echo(
        f"NPPES pull complete: {stats['unique_providers']} providers, "
        f"{stats['unique_practices']} practices, "
        f"{stats['zips_with_results']}/{stats['total_zips']} zips had results."
    )


@app.command("build-practices")
def build_practices_cmd() -> None:
    """Build state/practices.json from NPPES summary + territory CSV."""
    root = _repo_root()
    try:
        stats = build_practices(root=root)
    except FileNotFoundError as e:
        typer.echo(f"ERROR: {e}", err=True)
        raise typer.Exit(1)
    typer.echo(
        f"Practices: {stats['total']} total "
        f"({stats['inserted']} inserted, {stats['updated']} updated)."
    )
    sources = stats.get("label_sources", {})
    if sources:
        typer.echo(
            "Name sources: "
            f"nppes={sources.get('nppes', 0)}, "
            f"manual={sources.get('manual', 0)}, "
            f"known={sources.get('known', 0)}, "
            f"fallback={sources.get('fallback', 0)}"
        )


@app.command("label-practice")
def label_practice_cmd(
    practice_id: str = typer.Argument(..., help="Practice UUID"),
    canonical_name: str = typer.Argument(..., help="Canonical practice name"),
    system: str | None = typer.Option(
        None, "--system", help="Optional parent system (e.g. North Health)"
    ),
) -> None:
    """Write a hand-label for one practice to data/manual_labels.yaml.

    Idempotent: rerunning with the same practice_id overwrites the entry.
    Takes effect on the next `field-os build-practices`.
    """
    root = _repo_root()
    # Validate id exists to prevent typos silently producing orphans.
    practices = load_practices(root)
    if not any(p.get("practice_id") == practice_id for p in practices):
        typer.echo(
            f"ERROR: no practice with id {practice_id!r}. "
            "Run `field-os build-practices` first or check the id in "
            "state/practices.json / data/labeling_worklist.csv.",
            err=True,
        )
        raise typer.Exit(1)
    path = data_dir(root) / "manual_labels.yaml"
    save_manual_label(path, practice_id=practice_id, name=canonical_name, system=system)
    typer.echo(
        f"Labeled {practice_id} -> {canonical_name!r}"
        + (f" (system: {system})" if system else "")
        + f". Wrote {path.relative_to(root)}."
    )
    typer.echo("Run `field-os build-practices` to apply.")


@app.command()
def stats() -> None:
    """Print totals by cluster, by tier, rad onc coverage, transfer zips."""
    root = _repo_root()
    practices = load_practices(root)
    if not practices:
        typer.echo("No practices on file. Run `field-os build-practices` first.")
        return

    total = len(practices)
    by_cluster: Counter = Counter(p.get("cluster", "—") for p in practices)
    by_tier: Counter = Counter(p.get("tier") or "—" for p in practices)
    by_cluster_tier: defaultdict = defaultdict(Counter)
    for p in practices:
        by_cluster_tier[p.get("cluster", "—")][p.get("tier") or "—"] += 1
    rad_onc = sum(1 for p in practices if p.get("has_rad_onc"))
    transfer = sum(1 for p in practices if p.get("is_transfer_zip"))
    cross_cutting = Counter(
        p.get("cross_cutting_system") for p in practices if p.get("cross_cutting_system")
    )

    typer.echo(f"Total practices: {total}")
    typer.echo(f"  Rad onc-capable: {rad_onc}")
    typer.echo(f"  Transfer zip (east-central IL): {transfer}")
    typer.echo("")
    typer.echo("By cluster:")
    for c in sorted(by_cluster):
        typer.echo(f"  {c:<24} {by_cluster[c]:>5}")
    typer.echo("")
    typer.echo("By tier:")
    for t in sorted(by_tier):
        typer.echo(f"  {t:<4} {by_tier[t]:>5}")
    typer.echo("")
    typer.echo("Tier A per cluster (anomaly if 0 in an active cluster):")
    for c in sorted(by_cluster_tier):
        a = by_cluster_tier[c].get("A", 0)
        flag = "  ⚠" if (a == 0 and c not in {"expansion_zone"}) else ""
        typer.echo(f"  {c:<24} A={a}{flag}")
    typer.echo("")
    if cross_cutting:
        typer.echo("Cross-cutting systems identified:")
        for sys_name, n in cross_cutting.most_common():
            typer.echo(f"  {sys_name:<40} {n:>4}")
    else:
        typer.echo("No cross-cutting systems identified yet (registry matching is "
                   "best-effort; grows with CRM + field intel).")


@app.command("plan-week")
def plan_week_cmd(
    cluster: str = typer.Argument(..., help="Target cluster (e.g. metro_north)"),
    start_date: str | None = typer.Option(None, "--start-date", help="ISO date; defaults to next Monday"),
) -> None:
    """Propose one week's route for CLUSTER. Prints Markdown to stdout."""
    from .clusters import GEOGRAPHIC_CLUSTERS

    if cluster not in GEOGRAPHIC_CLUSTERS:
        typer.echo(
            f"ERROR: unknown cluster {cluster!r}. "
            f"Valid: {', '.join(GEOGRAPHIC_CLUSTERS)}",
            err=True,
        )
        raise typer.Exit(2)

    root = _repo_root()
    if start_date:
        sd = date.fromisoformat(start_date)
    else:
        today = date.today()
        sd = today + timedelta(days=(7 - today.weekday()) % 7 or 7)

    wp = plan_week(cluster, sd, root=root)
    typer.echo(render_week_markdown(wp))


@app.command()
def discovery(
    start_date: str | None = typer.Option(None, "--start-date", help="ISO date; defaults to next Monday"),
) -> None:
    """Generate the 3-week discovery plan for the 91 transfer-zip practices."""
    root = _repo_root()
    if start_date:
        sd = date.fromisoformat(start_date)
    else:
        today = date.today()
        sd = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
    plan = plan_discovery(sd, root=root)
    typer.echo(render_discovery_markdown(plan))


@app.command()
def brief(practice_id: str = typer.Argument(..., help="Practice UUID")) -> None:
    """Render a pre-call brief for one practice."""
    root = _repo_root()
    try:
        typer.echo(render_brief(practice_id, root=root))
    except KeyError as e:
        typer.echo(f"ERROR: {e}", err=True)
        raise typer.Exit(1)


@app.command("daily-card")
def daily_card_cmd(
    target_date: str = typer.Argument(..., help="ISO date for the card"),
) -> None:
    """Render a blank daily capture card for DATE's planned visits."""
    root = _repo_root()
    d = date.fromisoformat(target_date)
    visits = visits_for_date(d, root=root)
    typer.echo(render_daily_card(d, visits, root=root))


@app.command("promise-log")
def promise_log_cmd() -> None:
    """Render the weekly promise log (open / kept / renegotiated)."""
    root = _repo_root()
    typer.echo(render_promise_log(root=root))


@app.command("export-excel")
def export_excel_cmd(
    out: Path = typer.Option(..., "--out", help="Output .xlsx path"),
) -> None:
    """Produce a printable .xlsx for the rep: per-cluster tabs, All practices,
    All providers (raw registry). Sorted by tier then total_providers desc.
    """
    root = _repo_root()
    if out.suffix.lower() != ".xlsx":
        typer.echo(
            f"ERROR: --out must end in .xlsx (got {out.suffix!r}).",
            err=True,
        )
        raise typer.Exit(2)
    counts = export_excel(out, root=root)
    typer.echo(f"Wrote {out}")
    for sheet, n in counts.items():
        typer.echo(f"  {sheet:<22} {n:>5} rows")


def main() -> None:  # pragma: no cover
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
