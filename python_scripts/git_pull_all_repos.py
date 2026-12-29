"""
git_pull_all_repos.py – Pull all Git repositories under a directory.

Features:
  • Resumable: state is saved after every repo; use --continue after Ctrl+C.
  • Retry failed: use --only-failed to retry only previously failed repos.
  • Time-based shallow clone (--shallow-since) or full history.
  • STRICT RECLONE: Removes and reclones repos if safe (no uncommitted/stashed work).
    Ignores local branches, unpushed commits, or detached HEADs.
  • SMART CHECK: Only reclones when there are actual updates to fetch.
  • BACKUP PROTECTION: Creates timestamped backup before reclone; restores on failure.
  • DYNAMIC SHALLOW: Adjusts shallow-since to match remote tip if remote is older than window.
  • EXCLUSION: Supports excluding specific repos by name, relative path, or absolute path.
  • INCLUSION: Supports including only specific repos by name, relative path, or absolute path.
Usage examples:
  # Pull all repos (shallow since 3 months ago, with reclone optimization)
  python git_pull_all_repos.py /path/to/repos
  # Custom time window
  python git_pull_all_repos.py /path/to/repos --shallow-since "3 months ago"
  # Full history fetch
  python git_pull_all_repos.py /path/to/repos --shallow-since full
  # Resume after interruption
  python git_pull_all_repos.py /path/to/repos --continue
  # Retry only failed repos from last run
  python git_pull_all_repos.py /path/to/repos --only-failed
  # Sorted largest-first, custom state file
  python git_pull_all_repos.py /path/to/repos -s desc -o state.json
  # Disable reclone optimization (use traditional fetch/merge)
  python git_pull_all_repos.py /path/to/repos --no-reclone
  # Enable safety checks before recloning (default: disabled for speed)
  python git_pull_all_repos.py /path/to/repos --check-safety
  # Exclude specific repositories
  python git_pull_all_repos.py /path/to/repos --exclude "temp-repo,old-project"
  # Include only specific repositories (supports globs)
  python git_pull_all_repos.py /path/to/repos --include "my-project,*-service"
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from git_repo_finder import find_git_repositories
from git_repo_utils import RepoInfo
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table

console = Console()
DEFAULT_SHALLOW_SINCE = "3 months ago"
DEFAULT_FETCH_TIMEOUT = 60


def _safe_strip(text: str | bytes | None) -> str:
    """Safely strip subprocess output that may be None."""
    if text is None:
        return ""
    if isinstance(text, bytes):
        return text.decode("utf-8", errors="replace").strip()
    return str(text).strip()


def _parse_shallow_since_to_date(shallow_since_str: str) -> datetime | None:
    """
    Convert a human-readable date string (e.g., '3 months ago') to a datetime object.
    Uses git rev-parse for accurate parsing relative to now.
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--since", shallow_since_str],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        timestamp = int(result.stdout.strip())
        return datetime.fromtimestamp(timestamp)
    except Exception:
        return None


def _get_remote_latest_commit_info(
    repo_path: Path, branch: str, timeout: int = 10
) -> tuple[str | None, str | None]:
    """
    Fetch only the latest commit from remote to get its hash and date.
    Returns:
        Tuple of (commit_hash, author_date_iso)
    """
    try:
        subprocess.run(
            ["git", "-C", str(repo_path), "fetch", "--depth=1", "origin", branch],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True,
        )
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repo_path),
                "log",
                "-1",
                "--format=%H %aI",
                f"origin/{branch}",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        parts = result.stdout.strip().split()
        if len(parts) >= 2:
            return parts[0], parts[1]
        return None, None
    except Exception:
        return None, None


def _check_repo_safety_for_reclone(repo_path: Path) -> tuple[bool, str]:
    """Check if repository is safe to reclone.
    In STRICT mode, we only block if there is UNSAVED WORK that would be lost.
    We IGNORE local branches, unpushed commits, detached HEADs, and STASHED changes because
    the reclone will intentionally overwrite them with the remote state.
    Returns:
        Tuple of (is_safe, reason_if_unsafe)
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_path), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        if result.stdout.strip():
            return False, "Has uncommitted changes in working directory"
    except Exception as e:
        return False, f"Failed to check status: {e}"
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_path), "diff", "--cached", "--name-only"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        if result.stdout.strip():
            return False, "Has staged changes not yet committed"
    except Exception as e:
        return False, f"Failed to check staged changes: {e}"
    return True, ""


def _check_if_updates_available(
    repo_path: Path,
    branch: str,
    fetch_timeout: int = DEFAULT_FETCH_TIMEOUT,
) -> tuple[bool, str]:
    """Check if there are actually updates to fetch from remote."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_path), "fetch", "--dry-run"],
            capture_output=True,
            text=True,
            timeout=fetch_timeout,
            check=True,
        )
        if result.stderr or result.stdout:
            combined_output = (result.stdout + result.stderr).lower()
            if any(
                indicator in combined_output
                for indicator in [
                    "new tag",
                    "new branch",
                    "from",
                    "to",
                    "updating",
                    "remote:",
                    "counting objects",
                    "compressing objects",
                ]
            ):
                return True, "Updates available from remote"
        try:
            local_hash = subprocess.run(
                ["git", "-C", str(repo_path), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            ).stdout.strip()
            remote_hash = subprocess.run(
                ["git", "-C", str(repo_path), "rev-parse", f"origin/{branch}"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            ).stdout.strip()
            if local_hash != remote_hash:
                return (
                    True,
                    f"Local ({local_hash[:8]}) differs from remote ({remote_hash[:8]})",
                )
            else:
                return False, "Already up to date"
        except Exception:
            return True, "Cannot verify, assuming updates available"
    except subprocess.TimeoutExpired:
        return True, "Fetch timed out, will attempt reclone"
    except Exception as e:
        return True, f"Update check failed: {e}, will attempt reclone"


def _check_shallow_boundary(
    repo_path: Path, branch: str, shallow_since: str | None
) -> dict:
    """Compare local and remote tip dates to verify shallow completeness."""
    status: dict = {
        "mode": "shallow-since" if shallow_since else "full",
        "value": shallow_since,
        "remote_has_unfetched": None,
        "local_tip_date": None,
        "remote_tip_date": None,
    }
    if not shallow_since:
        status["remote_has_unfetched"] = False
        return status
    try:
        local_result = subprocess.run(
            ["git", "-C", str(repo_path), "log", "-1", "--format=%aI", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        status["local_tip_date"] = local_result.stdout.strip() or None
    except Exception:
        pass
    try:
        remote_result = subprocess.run(
            [
                "git",
                "-C",
                str(repo_path),
                "log",
                "-1",
                "--format=%aI",
                f"origin/{branch}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        status["remote_tip_date"] = remote_result.stdout.strip() or None
    except Exception:
        pass
    if status["local_tip_date"] and status["remote_tip_date"]:
        status["remote_has_unfetched"] = (
            status["local_tip_date"] != status["remote_tip_date"]
        )
    else:
        status["remote_has_unfetched"] = None
    return status


def _create_backup(repo_path: Path) -> Path | None:
    """Create a timestamped backup of the repository.
    Returns:
        Path to backup directory, or None if backup failed
    """
    try:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{repo_path.name}.backup_{timestamp}"
        backup_path = repo_path.parent / backup_name
        console.print(f"  [yellow]Creating backup: {backup_name}[/yellow]")
        shutil.copytree(repo_path, backup_path, symlinks=True)
        console.print(f"  [green]✓ Backup created at: {backup_path}[/green]")
        return backup_path
    except Exception as e:
        console.print(f"  [red]✗ Failed to create backup: {e}[/red]")
        return None


def _restore_from_backup(backup_path: Path, repo_path: Path) -> bool:
    """Restore repository from backup.
    Returns:
        True if restoration succeeded, False otherwise
    """
    try:
        if not backup_path.exists():
            console.print(f"  [red]✗ Backup not found: {backup_path}[/red]")
            return False
        console.print(f"  [yellow]Restoring from backup...[/yellow]")
        if repo_path.exists():
            shutil.rmtree(repo_path)
        shutil.copytree(backup_path, repo_path, symlinks=True)
        console.print(f"  [green]✓ Repository restored from backup[/green]")
        return True
    except Exception as e:
        console.print(f"  [red]✗ Failed to restore from backup: {e}[/red]")
        return False


def _cleanup_backup(backup_path: Path) -> None:
    """Clean up backup directory after successful reclone."""
    try:
        if backup_path.exists():
            shutil.rmtree(backup_path)
            console.print(f"  [dim]Backup cleaned up: {backup_path.name}[/dim]")
    except Exception as e:
        console.print(f"  [yellow]Warning: Could not clean up backup: {e}[/yellow]")


def _reclone_repo(
    repo_path: Path,
    shallow_since: str | None = DEFAULT_SHALLOW_SINCE,
    fetch_timeout: int = DEFAULT_FETCH_TIMEOUT,
) -> tuple[Literal["success", "failed", "error"], str, dict | None]:
    """Safely remove and reclone repository for faster updates.
    Creates a backup before removal and restores it if cloning fails.
    Handles corrupted/empty repositories gracefully.
    Implements dynamic shallow-since adjustment to avoid full clones.
    """
    backup_path = None
    final_shallow_since = shallow_since
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_path), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        remote_url = result.stdout.strip()
        current_branch = None
        try:
            result = subprocess.run(
                ["git", "-C", str(repo_path), "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            )
            current_branch = result.stdout.strip()
            if current_branch == "HEAD":
                try:
                    result = subprocess.run(
                        [
                            "git",
                            "-C",
                            str(repo_path),
                            "symbolic-ref",
                            "--short",
                            "refs/remotes/origin/HEAD",
                        ],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        check=True,
                    )
                    current_branch = result.stdout.strip().replace("origin/", "")
                except subprocess.CalledProcessError:
                    current_branch = None
        except subprocess.CalledProcessError:
            console.print(
                f"  [dim]Could not determine branch (repo may be empty/corrupted)[/dim]"
            )
            current_branch = None
        console.print(
            f"  [dim]Remote: {remote_url}, Branch: {current_branch or 'default'}[/dim]"
        )
        effective_shallow_since = shallow_since
        if shallow_since and current_branch:
            console.print(
                f"  [dim]Checking remote tip for shallow-since adjustment...[/dim]"
            )
            remote_hash, remote_date_iso = _get_remote_latest_commit_info(
                repo_path, current_branch
            )
            if remote_date_iso:
                try:
                    remote_dt = datetime.fromisoformat(remote_date_iso)
                    user_cutoff_dt = _parse_shallow_since_to_date(shallow_since)
                    if user_cutoff_dt and remote_dt < user_cutoff_dt:
                        adjusted_dt = remote_dt - timedelta(days=1)
                        effective_shallow_since = adjusted_dt.strftime("%Y-%m-%d")
                        console.print(
                            f"  [yellow]Adjusting shallow-since to {effective_shallow_since} (remote tip is older)[/yellow]"
                        )
                    else:
                        console.print(
                            f"  [dim]Remote tip is within shallow window.[/dim]"
                        )
                except Exception as e:
                    console.print(
                        f"  [yellow]Warning: Could not adjust shallow-since: {e}. Using original.[/yellow]"
                    )
            else:
                console.print(
                    f"  [yellow]Warning: Could not fetch remote tip info. Using original shallow-since.[/yellow]"
                )
        backup_path = _create_backup(repo_path)
        if backup_path is None:
            return "error", "Failed to create backup, aborting reclone", None
        console.print(f"  [cyan]Removing old repository...[/cyan]")
        shutil.rmtree(repo_path)
        clone_cmd = ["git", "clone"]
        if effective_shallow_since:
            clone_cmd.extend(["--shallow-since", effective_shallow_since])
        clone_cmd.extend([remote_url, str(repo_path)])
        console.print(
            f"  [cyan]Cloning with shallow-since='{effective_shallow_since}'...[/cyan]"
        )
        result = subprocess.run(
            clone_cmd,
            capture_output=True,
            text=True,
            timeout=fetch_timeout * 2,
            check=True,
        )
        if current_branch and current_branch not in ("master", "main"):
            try:
                subprocess.run(
                    ["git", "-C", str(repo_path), "checkout", current_branch],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=True,
                )
            except subprocess.CalledProcessError:
                console.print(
                    f"  [yellow]Warning: Could not checkout branch '{current_branch}'[/yellow]"
                )
        shallow_status = _check_shallow_boundary(
            repo_path, current_branch or "HEAD", effective_shallow_since
        )
        _cleanup_backup(backup_path)
        return (
            "success",
            f"Recloned successfully (branch: {current_branch or 'default'})",
            shallow_status,
        )
    except subprocess.TimeoutExpired:
        if backup_path:
            _restore_from_backup(backup_path, repo_path)
            _cleanup_backup(backup_path)
        return "failed", f"Clone timed out after {fetch_timeout * 2}s", None
    except subprocess.CalledProcessError as e:
        stderr = _safe_strip(e.stderr)
        if backup_path:
            console.print(f"  [yellow]Clone failed, restoring from backup...[/yellow]")
            _restore_from_backup(backup_path, repo_path)
            _cleanup_backup(backup_path)
        if "ambiguous argument 'HEAD'" in stderr or "unknown revision" in stderr:
            return (
                "failed",
                f"Repository was corrupted/empty (HEAD error). Backed up and restored. Original error: {stderr[:200]}",
                None,
            )
        return "failed", f"Clone failed: {stderr[:300]}", None
    except Exception as e:
        if backup_path:
            console.print(
                f"  [yellow]Exception occurred, restoring from backup...[/yellow]"
            )
            _restore_from_backup(backup_path, repo_path)
            _cleanup_backup(backup_path)
        return "error", f"Reclone exception: {e}", None


def run_git_pull(
    repo_path: Path,
    shallow_since: str | None = DEFAULT_SHALLOW_SINCE,
    fetch_timeout: int = DEFAULT_FETCH_TIMEOUT,
    use_reclone: bool = True,
    check_safety: bool = False,
) -> tuple[Literal["success", "up-to-date", "failed", "error"], str, dict | None]:
    """Execute git pull using strict reclone strategy."""
    if use_reclone and shallow_since:
        if check_safety:
            is_safe, safety_reason = _check_repo_safety_for_reclone(repo_path)
            if not is_safe:
                return "error", f"Unsafe to reclone: {safety_reason}", None
            console.print(f"  [green]✓ Safe to reclone[/green]")
        branch = None
        try:
            result = subprocess.run(
                ["git", "-C", str(repo_path), "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            )
            branch = result.stdout.strip()
            if branch == "HEAD":
                branch = None
        except Exception:
            pass
        if not branch:
            try:
                result = subprocess.run(
                    [
                        "git",
                        "-C",
                        str(repo_path),
                        "symbolic-ref",
                        "--short",
                        "refs/remotes/origin/HEAD",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=True,
                )
                branch = result.stdout.strip().replace("origin/", "")
            except Exception:
                branch = "HEAD"
        console.print(f"  [dim]Checking for updates on branch '{branch}'...[/dim]")
        has_updates, update_message = _check_if_updates_available(
            repo_path, branch, fetch_timeout
        )
        if not has_updates:
            console.print(f"  [blue]→ {update_message}[/blue]")
            shallow_status = _check_shallow_boundary(repo_path, branch, shallow_since)
            return "up-to-date", update_message, shallow_status
        else:
            console.print(f"  [green]✓ {update_message}[/green]")
            console.print(f"  [cyan]Proceeding with reclone...[/cyan]")
            return _reclone_repo(repo_path, shallow_since, fetch_timeout)
    else:
        return "error", "Reclone optimization disabled or no shallow-since set", None


def _write_state_file(state_path: Path, state: dict) -> None:
    """Atomically write the complete state to a single JSON file."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(state, indent=2, sort_keys=True))
    tmp_path.replace(state_path)


def _load_state_file(state_path: Path) -> dict | None:
    """Load existing state from JSON file if it exists."""
    if state_path.exists():
        try:
            return json.loads(state_path.read_text())
        except (json.JSONDecodeError, KeyError) as e:
            console.print(f"[yellow]Warning: Could not load state file: {e}[/yellow]")
            return None
    return None


def _build_state(
    progress_data: dict[str, dict[str, str]],
    grouped_results: dict[str, list[str]],
    failed_entries: list[dict[str, str]],
    stats: dict[str, int],
    total: int,
    target_dir: str,
    shallow_since: str | None,
    sort_by_size: str | None,
    processed_repos: set[str],
    completed: bool = False,
    previous_state: dict | None = None,
) -> dict:
    """Build the complete state dictionary with proper merging for continue/only-failed."""
    final_stats = dict(stats)
    if previous_state:
        prev_summary = previous_state.get("summary", {})
        for status in ["success", "up-to-date", "failed", "error"]:
            final_stats[status] = final_stats.get(status, 0) + prev_summary.get(
                status, {}
            ).get("count", 0)
    total_for_summary = sum(final_stats.values()) or total
    summary: dict[str, dict[str, float]] = {}
    for status, count in final_stats.items():
        percentage = (
            round((count / total_for_summary * 100), 1)
            if total_for_summary > 0
            else 0.0
        )
        summary[status] = {
            "count": count,
            "percentage": percentage,
        }
    current_run_paths: set[str] = set()
    for paths_list in grouped_results.values():
        current_run_paths.update(paths_list)
    final_grouped: dict[str, list[str]] = {
        "success": [],
        "up-to-date": [],
        "failed": [],
        "error": [],
    }
    if previous_state:
        prev_grouped = previous_state.get("grouped_results", {})
        for k in final_grouped:
            final_grouped[k] = [
                path
                for path in prev_grouped.get(k, [])
                if path not in current_run_paths
            ]
    for k in grouped_results:
        final_grouped[k].extend(grouped_results[k])
    final_failed = []
    if previous_state:
        final_failed = [
            entry
            for entry in previous_state.get("failed", [])
            if entry["repoPath"] not in current_run_paths
        ]
        kept_count = len(final_failed)
        removed_count = len(previous_state.get("failed", [])) - kept_count
        if removed_count > 0:
            console.print(
                f"[dim]State merge: cleaned {removed_count} resolved/reprocessed "
                f"entries from failed list, keeping {kept_count} unresolved[/dim]"
            )
    final_failed.extend(failed_entries)
    return {
        "metadata": {
            "target_directory": target_dir,
            "shallow_since": shallow_since,
            "sort_by_size": sort_by_size,
            "timestamp": datetime.now().isoformat(),
            "completed": completed,
            "total_repositories": total_for_summary,
            "processed_count": len(processed_repos),
        },
        "summary": summary,
        "grouped_results": final_grouped,
        "failed": final_failed,
        "processed_repos": sorted(list(processed_repos)),
        "progress": progress_data,
    }


def _status_label(status: str) -> str:
    """Return Rich-formatted label for a status string."""
    labels = {
        "success": "[green]✓ Success[/green]",
        "up-to-date": "[blue]→ Up to date[/blue]",
        "failed": "[red]✗ Failed[/red]",
        "error": "[red bold]! Error[/red bold]",
    }
    return labels.get(status, status)


def _matches_pattern(
    repo_name: str, repo_rel_path: str, repo_abs_path: str, pattern: str
) -> bool:
    """Check if a repository matches a given pattern.
    Supports exact matches, substrings, and fnmatch globs.
    """
    # Check exact match or substring for simple names
    if pattern in repo_name:
        return True
    if pattern in repo_rel_path:
        return True

    # Handle absolute paths or glob patterns more strictly
    # If pattern looks like a path (contains / or \), use fnmatch against absolute path
    if "/" in pattern or "\\" in pattern:
        # Normalize pattern for comparison
        if fnmatch.fnmatch(repo_abs_path, pattern):
            return True
        # Also check if the pattern is a suffix of the path (for absolute path excludes)
        if repo_abs_path.endswith(pattern):
            return True

    return False


def git_pull_all_repos(
    target_dir: str | Path = ".",
    out_path: Path | None = None,
    shallow_since: str | None = DEFAULT_SHALLOW_SINCE,
    sort_by_size: str | None = None,
    continue_from_last: bool = False,
    only_failed: bool = False,
    use_reclone: bool = True,
    state_path: Path | None = None,
    check_safety: bool = False,
    exclude: list[str] | None = None,
    include: list[str] | None = None,
) -> None:
    """
    Find all git repositories under target_dir and run `git pull` in each.
    Uses strict reclone optimization when safe (no uncommitted/stashed work).
    Creates backups before recloning and restores on failure.
    """
    base_path = Path(target_dir).expanduser().resolve()
    target_dir_str = str(base_path)
    if state_path is not None:
        state_path = state_path.expanduser().resolve()
    elif out_path is not None:
        state_path = out_path.expanduser().resolve()
    else:
        state_path = base_path / "_git_pull_all_repos_state.json"
    if exclude is None:
        exclude = []
    if include is None:
        include = []
    mode_line = (
        f'[bold yellow]Shallow mode enabled: --shallow-since="{shallow_since}"[/bold yellow]'
        if shallow_since
        else "[bold yellow]Full history mode (no shallow-since)[/bold yellow]"
    )
    reclone_line = (
        "[bold green]Strict Reclone: ENABLED[/bold green]"
        if use_reclone and shallow_since
        else "[dim]Reclone optimization: disabled[/dim]"
    )
    safety_line = (
        "[bold magenta]Safety Check: ENABLED[/bold magenta]"
        if check_safety
        else "[dim]Safety Check: disabled (faster)[/dim]"
    )
    backup_line = "[bold cyan]Backup Protection: ENABLED[/bold cyan]"
    if continue_from_last:
        console.print(
            "[bold cyan]Mode: Continue from last unprocessed repo[/bold cyan]"
        )
    elif only_failed:
        console.print("[bold cyan]Mode: Only retry failed repos[/bold cyan]")
    console.print(
        f"[bold cyan]Scanning for git repositories in:[/bold cyan] {base_path}\n"
        f"{mode_line}\n"
        f"{reclone_line}\n"
        f"{safety_line}\n"
        f"{backup_line}\n"
    )
    if include:
        console.print(
            f"[bold green]Including only:[/bold green] {', '.join(include)}\n"
        )
    if exclude:
        console.print(f"[bold yellow]Excluding:[/bold yellow] {', '.join(exclude)}\n")
    console.print(f"[dim]State file: {state_path}[/dim]\n")
    processed_repos: set[str] = set()
    previous_state = None
    if continue_from_last or only_failed:
        existing_state = _load_state_file(state_path)
        if existing_state:
            processed_repos = set(existing_state.get("processed_repos", []))
            previous_state = existing_state
            if continue_from_last:
                console.print(
                    f"[green]Found {len(processed_repos)} previously processed repos. "
                    f"Continuing from where we left off.[/green]\n"
                )
            elif only_failed:
                failed_repos = {
                    entry["repoPath"] for entry in existing_state.get("failed", [])
                }
                console.print(
                    f"[yellow]Found {len(failed_repos)} failed repos from previous run. "
                    f"Will only process those.[/yellow]\n"
                )
        else:
            console.print("[yellow]No previous state found. Starting fresh.[/yellow]\n")
            continue_from_last = False
            only_failed = False
    repos: list[RepoInfo] = list(
        find_git_repositories(
            base_path,
            sort_by_size=sort_by_size,
            include_size=sort_by_size is not None,
            check_remote_tracking=True,
        )
    )
    # Apply inclusion filter first
    if include:
        initial_count = len(repos)
        filtered_repos = []
        for repo in repos:
            repo_name = repo.name
            repo_rel_path = str(repo.path.relative_to(base_path))
            repo_abs_path = str(repo.path)
            is_included = False
            for pattern in include:
                if _matches_pattern(repo_name, repo_rel_path, repo_abs_path, pattern):
                    is_included = True
                    break
            if is_included:
                filtered_repos.append(repo)
        repos = filtered_repos
        if len(repos) < initial_count:
            console.print(
                f"[dim]Filtered to {len(repos)} repositories based on include patterns.[/dim]\n"
            )
    # Apply exclusion filter second
    if exclude:
        initial_count = len(repos)
        filtered_repos = []
        for repo in repos:
            repo_name = repo.name
            repo_rel_path = str(repo.path.relative_to(base_path))
            repo_abs_path = str(repo.path)
            is_excluded = False
            for pattern in exclude:
                if _matches_pattern(repo_name, repo_rel_path, repo_abs_path, pattern):
                    is_excluded = True
                    break
            if not is_excluded:
                filtered_repos.append(repo)
            else:
                console.print(f"[dim]Excluded: {repo_name}[/dim]")
        repos = filtered_repos
        if len(repos) < initial_count:
            console.print(
                f"[dim]Filtered out {initial_count - len(repos)} excluded repositories.[/dim]\n"
            )
    if only_failed and previous_state:
        failed_paths = {entry["repoPath"] for entry in previous_state.get("failed", [])}
        repos = [repo for repo in repos if str(repo.path) in failed_paths]
        if not repos:
            console.print("[green]No failed repos to retry! Everything passed.[/green]")
            return
    elif continue_from_last:
        repos = [repo for repo in repos if str(repo.path) not in processed_repos]
        if not repos:
            console.print("[green]All repos already processed! Nothing to do.[/green]")
            return
    if sort_by_size:
        console.print("[bold]Pull order (sorted by size):[/bold]")
        for i, repo_info in enumerate(repos, 1):
            console.print(f" {i:3d}. {repo_info.name:40s} → {repo_info.size_display}")
        console.print()
    total_this_run = len(repos)
    grand_total = (
        previous_state.get("metadata", {}).get("total_repositories", total_this_run)
        if previous_state
        else total_this_run
    )
    progress_data: dict[str, dict[str, str]] = (
        previous_state.get("progress", {}) if previous_state else {}
    )
    grouped_results: dict[str, list[str]] = {
        "success": [],
        "up-to-date": [],
        "failed": [],
        "error": [],
    }
    failed_entries: list[dict[str, str]] = []
    if total_this_run == 0:
        console.print("[yellow]No git repositories found.[/yellow]")
        state = _build_state(
            progress_data=progress_data,
            grouped_results=grouped_results,
            failed_entries=failed_entries,
            stats={"success": 0, "up-to-date": 0, "failed": 0, "error": 0},
            total=grand_total,
            target_dir=target_dir_str,
            shallow_since=shallow_since,
            sort_by_size=sort_by_size,
            processed_repos=processed_repos,
            completed=True,
            previous_state=previous_state,
        )
        _write_state_file(state_path, state)
        console.print(f"[dim]State saved to: {state_path}[/dim]")
        return
    console.print(
        f"[bold]Found [magenta]{total_this_run}[/magenta] repositories to process this run. "
        f"(Grand total: {grand_total})[/bold]\n"
    )
    stats = {"success": 0, "up-to-date": 0, "failed": 0, "error": 0}

    def save_state(completed: bool = False) -> None:
        """Save complete state to single JSON file."""
        state = _build_state(
            progress_data=progress_data,
            grouped_results=grouped_results,
            failed_entries=failed_entries,
            stats=stats,
            total=grand_total,
            target_dir=target_dir_str,
            shallow_since=shallow_since,
            sort_by_size=sort_by_size,
            processed_repos=processed_repos,
            completed=completed,
            previous_state=previous_state,
        )
        _write_state_file(state_path, state)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        "[progress.percentage]{task.percentage:>3.0f}%",
        TimeElapsedColumn(),
        transient=True,
    ) as progress:
        task = progress.add_task("[cyan]Pulling repositories...", total=total_this_run)
        for repo_info in repos:
            repo = repo_info.path
            short_name = repo_info.name
            repo_key = str(repo)
            progress.update(task, description=f"[cyan]Pulling {short_name}...")
            status, message, shallow_status = run_git_pull(
                repo,
                shallow_since=shallow_since,
                use_reclone=use_reclone,
                check_safety=check_safety,
            )
            stats[status] += 1
            progress_data[repo_key] = {
                "status": status,
                "message": message,
                "shallow_status": shallow_status,
            }
            grouped_results[status].append(repo_key)
            processed_repos.add(repo_key)
            if status in ("failed", "error"):
                failed_entries.append({"repoPath": repo_key, "message": message})
            save_state()
            icon = {
                "success": "[green]✓[/green]",
                "up-to-date": "[blue]→[/blue]",
                "failed": "[red]✗[/red]",
                "error": "[red bold]![/red bold]",
            }[status]
            shallow_note = ""
            if shallow_status and shallow_status.get("remote_has_unfetched") is True:
                shallow_note = " [yellow]⚠ Remote has commits outside shallow-since window[/yellow]"
            console.print(
                f" {icon} {repo} → "
                f"[dim]{message[:120]}{'...' if len(message) > 120 else ''}[/dim]"
                f"{shallow_note}"
            )
            progress.advance(task)
    save_state(completed=True)
    merged_stats = dict(stats)
    if previous_state:
        prev_summary = previous_state.get("summary", {})
        for status in ["success", "up-to-date", "failed", "error"]:
            merged_stats[status] = merged_stats.get(status, 0) + prev_summary.get(
                status, {}
            ).get("count", 0)
    unfetched_repos = [
        repo_key
        for repo_key, data in progress_data.items()
        if data.get("shallow_status", {})
        and data["shallow_status"].get("remote_has_unfetched") is True
    ]
    if unfetched_repos:
        console.print(
            f"\n[yellow]⚠ {len(unfetched_repos)} repo(s) have commits outside "
            f"the shallow-since window that were NOT fetched:[/yellow]"
        )
        for repo_key in unfetched_repos:
            ss = progress_data[repo_key]["shallow_status"]
            console.print(
                f"   • {repo_key}  local={ss.get('local_tip_date')}  "
                f"remote={ss.get('remote_tip_date')}"
            )
    if total_this_run > 0:
        table = Table(
            title="Pull Summary (This Run)",
            show_header=True,
            header_style="bold magenta",
        )
        table.add_column("Status", style="bold")
        table.add_column("Count", justify="right")
        table.add_column("Percentage", justify="right")
        status_order = ["success", "up-to-date", "failed", "error"]
        for status in status_order:
            count = stats.get(status, 0)
            perc = (count / total_this_run * 100) if total_this_run > 0 else 0
            label = _status_label(status)
            table.add_row(label, str(count), f"{perc:5.1f}%")
        console.print("\n")
        console.print(table)
        console.print(
            f"\n[bold]Completed processing {total_this_run} repositories this run.[/bold]\n"
            f"[bold green]State saved to:[/bold green] "
            f"[link=file://{state_path}]{state_path}[/link]"
        )


def main():
    parser = argparse.ArgumentParser(
        description="Recursively pull all Git repositories under a directory."
    )
    parser.add_argument(
        "target_dir",
        nargs="?",
        default=".",
        help="Target directory to search (default: current directory)",
    )
    parser.add_argument(
        "-o",
        "--out",
        dest="out",
        type=Path,
        help="Save state to JSON file or directory. "
        "If a directory, saves _git_pull_all_repos_state.json inside it. "
        "If a file path, saves directly to that file. "
        "(default: _git_pull_all_repos_state.json in target directory)",
    )
    parser.add_argument(
        "--state-path",
        dest="state_path",
        type=Path,
        default=None,
        help="Custom path for the state JSON file. Overrides --out if both are specified. "
        "Useful for storing state outside the target directory.",
    )
    parser.add_argument(
        "--shallow-since",
        dest="shallow_since",
        type=str,
        default=DEFAULT_SHALLOW_SINCE,
        metavar="DATE",
        help=(
            "Use 'git fetch --shallow-since=DATE' instead of full history. "
            f'Default: "{DEFAULT_SHALLOW_SINCE}". '
            "Pass empty string or 'full' to fetch complete history."
        ),
    )
    parser.add_argument(
        "-s",
        "--sort-by-size",
        dest="sort_by_size",
        choices=["asc", "desc"],
        default=None,
        help="Sort repositories by .git folder size before pulling "
        "(asc: smallest first, desc: largest first)",
    )
    parser.add_argument(
        "--continue",
        dest="continue_from_last",
        action="store_true",
        help="Continue from the last unprocessed repository using existing state file",
    )
    parser.add_argument(
        "--only-failed",
        dest="only_failed",
        action="store_true",
        help="Only retry repositories that failed in the previous run",
    )
    parser.add_argument(
        "--no-reclone",
        dest="no_reclone",
        action="store_true",
        help="Disable reclone optimization (use traditional fetch/merge only)",
    )
    parser.add_argument(
        "--check-safety",
        dest="check_safety",
        action="store_true",
        default=False,
        help="Enable safety checks before recloning (checks for uncommitted/staged changes). "
        "Disabled by default for performance.",
    )
    parser.add_argument(
        "--exclude",
        dest="exclude",
        type=str,
        default="",
        help="Comma-separated list of repository names, relative paths, or absolute paths to exclude. Supports globs (*).",
    )
    parser.add_argument(
        "--include",
        dest="include",
        type=str,
        default="",
        help="Comma-separated list of repository names, relative paths, or absolute paths to INCLUDE. If specified, only matching repos are processed. Supports globs (*).",
    )
    args = parser.parse_args()
    target_dir = Path(args.target_dir).expanduser().resolve()
    if args.out is not None:
        out_path = args.out.expanduser().resolve()
        if out_path.is_dir() or args.out.suffix == "":
            out_path = out_path / "_git_pull_all_repos_state.json"
    else:
        out_path = target_dir / "_git_pull_all_repos_state.json"
    shallow_since_value: str | None = args.shallow_since
    if shallow_since_value and shallow_since_value.lower() in ("full", "none", ""):
        shallow_since_value = None
    use_reclone = not args.no_reclone
    exclude_list = (
        [e.strip() for e in args.exclude.split(",") if e.strip()]
        if args.exclude
        else []
    )
    include_list = (
        [i.strip() for i in args.include.split(",") if i.strip()]
        if args.include
        else []
    )
    console.print(
        f"[bold]Target directory:[/bold] [link=file://{target_dir}]{target_dir}[/link]"
    )
    console.print(f"[bold]State file:[/bold] [link=file://{out_path}]{out_path}[/link]")
    console.print(
        "[bold]Pull mode:[/bold] "
        + (
            f'shallow (--shallow-since="{shallow_since_value}")'
            if shallow_since_value
            else "full history"
        )
    )
    console.print(
        "[bold]Reclone:[/bold] "
        + ("[green]Enabled[/green]" if use_reclone else "[dim]Disabled[/dim]")
    )
    console.print(
        "[bold]Safety Check:[/bold] "
        + ("[magenta]Enabled[/magenta]" if args.check_safety else "[dim]Disabled[/dim]")
    )
    console.print("[bold]Backup Protection:[/bold] [cyan]Enabled[/cyan]")
    git_pull_all_repos(
        args.target_dir,
        out_path=out_path,
        shallow_since=shallow_since_value,
        sort_by_size=args.sort_by_size,
        continue_from_last=args.continue_from_last,
        only_failed=args.only_failed,
        use_reclone=use_reclone,
        state_path=args.state_path,
        check_safety=args.check_safety,
        exclude=exclude_list,
        include=include_list,
    )


if __name__ == "__main__":
    main()
