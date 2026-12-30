"""
Git Repository Scanner

A utility to recursively scan directories for Git repositories and extract
metadata such as last commit details, changed files, and README information.

Python API Usage Examples:
    1. Basic Scan:
        from git_repo_scanner import scan_git_repositories

        # Scan current directory for repos active in the last 6 months
        results, skipped = scan_git_repositories('.')

        for repo in results:
            print(f"{repo['repo_path']}: {repo['last_commit']['date']}")

    2. Custom Filter & Output:
        import json
        from git_repo_scanner import scan_git_repositories

        # Scan a specific path, including all history (0 months filter)
        results, skipped = scan_git_repositories('/home/user/code', months_filter=0)

        with open('my_repos.json', 'w') as f:
            json.dump(results, f, indent=2, default=str)

CLI Usage Examples:
    1. Scan current directory (default 6-month filter):
        $ python git_repo_scanner.py

    2. Scan a specific directory:
        $ python git_repo_scanner.py /path/to/projects

    3. Disable time filter (scan all repos regardless of age):
        $ python git_repo_scanner.py /path/to/projects --months 0

    4. Change activity window to 1 year:
        $ python git_repo_scanner.py . --months 12

    5. Specify a custom output filename:
        $ python git_repo_scanner.py /var/www --output report.json
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

try:
    from git import GitCommandError, Repo
except ImportError:
    print("Error: GitPython is not installed. Please run: pip install GitPython")
    sys.exit(1)


def find_git_repositories(base_dir: str) -> list[Path]:
    """
    Recursively find all Git repositories under a base directory.

    Args:
        base_dir: The root directory to search from

    Returns:
        List of paths to detected Git repositories
    """
    git_repos = []
    base_path = Path(base_dir).resolve()

    if not base_path.exists():
        raise FileNotFoundError(f"Base directory does not exist: {base_dir}")

    # Walk through all directories
    for root, dirs, files in os.walk(base_path):
        # Check if current directory contains a .git folder/file
        git_path = Path(root) / ".git"
        if git_path.exists():
            # Verify it's actually a git repository
            try:
                repo = Repo(str(root))
                if not repo.bare:
                    git_repos.append(Path(root))
                    # Don't recurse into subdirectories of a found repo
                    # to avoid finding nested repos within the same repo
                    dirs.clear()
            except (GitCommandError, Exception):
                pass

    return git_repos


def find_readme_file(repo: Repo) -> tuple[str | None, str | None]:
    """
    Find the README file in the repository using a generic approach.

    Args:
        repo: GitPython Repo object

    Returns:
        Tuple of (readme_path, readme_filename) or (None, None) if not found
    """
    try:
        # Get the tree from the latest commit
        tree = repo.head.commit.tree

        # First check root level
        for item in tree:
            if item.name.upper().startswith("README"):
                return item.path, item.name

        # If not in root, search recursively (but limit depth for performance)
        for item in tree.traverse():
            if item.type == "blob":
                # Check if it's in the root or first-level directory
                path_parts = Path(item.path).parts
                if len(path_parts) <= 2:  # Root or one level deep
                    if item.name.upper().startswith("README"):
                        return item.path, item.name

        return None, None
    except Exception as e:
        print(f"Error finding README: {e}")
        return None, None


def get_last_commit_info(repo: Repo) -> dict | None:
    """
    Extract information about the last commit in a repository.

    Args:
        repo: GitPython Repo object

    Returns:
        Dictionary with commit information or None if error occurs
    """
    try:
        # Get the latest commit
        last_commit = repo.head.commit

        # Get commit date (committed_date is when the commit was made)
        commit_date = datetime.fromtimestamp(last_commit.committed_date)

        # Get hex SHA of the commit
        commit_hex = last_commit.hexsha

        # Get files that were modified/added/deleted in this specific commit
        # Compare with parent commit if available
        files_changed = []
        if last_commit.parents:
            parent = last_commit.parents[0]
            diff_index = last_commit.diff(parent)
            for diff_item in diff_index:
                if diff_item.a_path:
                    files_changed.append(diff_item.a_path)
                if diff_item.b_path and diff_item.b_path != diff_item.a_path:
                    files_changed.append(diff_item.b_path)
        else:
            # Initial commit: We can't diff against a parent, so we list
            # all files in the tree as "changed" for context.
            tree = last_commit.tree
            for item in tree.traverse():
                if item.type == "blob":
                    files_changed.append(item.path)

        # Find README info
        readme_path, readme_name = find_readme_file(repo)
        readme_last_commit_date = None

        if readme_path:
            try:
                # Get the last commit that modified the README file
                readme_commits = list(repo.iter_commits(paths=readme_path, max_count=1))
                if readme_commits:
                    readme_commit = readme_commits[0]
                    readme_last_commit_date = datetime.fromtimestamp(
                        readme_commit.committed_date
                    )
            except Exception as e:
                print(f"Error getting README commit date: {e}")

        return {
            "repo_path": str(repo.working_tree_dir),
            "last_commit": {
                "hex": commit_hex,
                "date": commit_date.isoformat(),
                "author": last_commit.author.name,
                "message": last_commit.message.strip(),
            },
            "files_changed_in_last_commit": files_changed,
            "readme": {
                "path": readme_path,
                "name": readme_name,
                "last_commit_date": readme_last_commit_date.isoformat()
                if readme_last_commit_date
                else None,
            },
        }
    except Exception as e:
        print(f"Error processing repository {repo.working_tree_dir}: {e}")
        return None


def scan_git_repositories(
    base_dir: str, months_filter: int = 6
) -> tuple[list[dict], int]:
    """
    Main function to scan for Git repositories and extract information.

    Results are sorted by last commit date in descending order (newest first).
    Only includes repositories with activity within the specified months.

    Args:
        base_dir: Base directory to search for Git repositories
        months_filter: Only include repos with commits in the last N months.
                       Use 0 to disable the filter.

    Returns:
        Tuple of (List of dictionaries containing repository information,
                  Number of skipped repositories)
    """
    print(f"Scanning for Git repositories in: {base_dir}")
    if months_filter > 0:
        print(f"Filtering for activity within the last {months_filter} months...\n")
    else:
        print("No time filter applied (scanning all repositories).\n")

    # Find all Git repositories
    repos = find_git_repositories(base_dir)
    print(
        f"Found {len(repos)} Git repositories total. Checking for recent activity...\n"
    )

    results = []
    cutoff_date = (
        datetime.now() - timedelta(days=months_filter * 30.44)
        if months_filter > 0
        else None
    )

    skipped_count = 0

    for repo_path in repos:
        try:
            repo = Repo(str(repo_path))

            # Check date filter before doing heavy processing
            if cutoff_date:
                try:
                    last_commit_date = datetime.fromtimestamp(
                        repo.head.commit.committed_date
                    )
                    if last_commit_date < cutoff_date:
                        skipped_count += 1
                        repo.close()
                        continue
                except Exception:
                    repo.close()
                    continue

            info = get_last_commit_info(repo)

            if info:
                results.append(info)

                # Print summary
                print(f"Processing: {repo_path}")
                print(f"  Last Commit: {info['last_commit']['hex'][:8]}...")
                print(f"  Date: {info['last_commit']['date']}")
                print(f"  Files changed: {len(info['files_changed_in_last_commit'])}")
                if info["readme"]["path"]:
                    print(f"  README: {info['readme']['path']}")
                    print(
                        f"  README last updated: {info['readme']['last_commit_date']}"
                    )
                else:
                    print(f"  README: Not found")
                print()

            repo.close()
        except Exception as e:
            print(f"  Error processing {repo_path}: {e}\n")

    # Sort by 'last_commit.date' in descending order (newest first)
    # ISO format strings are lexicographically sortable
    results.sort(key=lambda x: x["last_commit"]["date"], reverse=True)

    return results, skipped_count


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Git Repository Scanner: Recursively scans a directory for Git repos and extracts metadata.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s /home/user/projects
  %(prog)s . --months 12
  %(prog)s /var/www --output custom_report.json
        """,
    )

    parser.add_argument(
        "base_dir",
        nargs="?",
        default=".",
        help="The base directory to scan for Git repositories (default: current directory)",
    )

    parser.add_argument(
        "--months",
        type=int,
        default=6,
        help="Only include repositories with commits in the last N months (default: 6). Use 0 to disable filter.",
    )

    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Custom output filename for the JSON report (default: git_repos_info.json in base_dir)",
    )

    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    try:
        base_directory = args.base_dir
        months_filter = args.months

        results, skipped_count = scan_git_repositories(
            base_directory, months_filter=months_filter
        )

        # Print top 5 most recently updated repos FIRST
        if results:
            print("\nTop 5 Most Recently Updated Repositories:")
            for i, repo in enumerate(results[:5]):
                print(f"{i + 1}. {repo['repo_path']}")
                print(f"   Date: {repo['last_commit']['date']}")
                print(f"   Author: {repo['last_commit']['author']}")

        # Print skipped count
        if skipped_count > 0:
            print(
                f"\nSkipped {skipped_count} repositories older than {months_filter} months."
            )

        # Determine output file path
        base_path = Path(base_directory).resolve()
        if args.output:
            # If custom output is provided, use it relative to current dir or as absolute
            output_file = Path(args.output)
            if not output_file.is_absolute():
                output_file = base_path / output_file
        else:
            output_file = base_path / "git_repos_info.json"

        with open(output_file, "w") as f:
            json.dump(results, f, indent=2, default=str)

        # Print final stats LAST
        print(f"\nTotal repositories processed: {len(results)}")
        print(f"Results saved to {output_file}")

    except FileNotFoundError as e:
        print(e)
        sys.exit(1)
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        sys.exit(1)
