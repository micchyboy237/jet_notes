"""
Git Repository Scanner

Recursively scans a base directory for Git repositories and extracts metadata
including last commit details, file lists, and README information.

Usage Examples:
    1. Basic Usage:
        from git_repo_scanner import scan_git_repositories

        results = scan_git_repositories('/path/to/projects')
        for repo in results:
            print(f"{repo['repo_path']}: {repo['last_commit']['date']}")

    2. Save to JSON:
        import json
        results = scan_git_repositories('/home/user/code')
        with open('repos.json', 'w') as f:
            json.dump(results, f, indent=2, default=str)

    3. Command Line Execution:
        python git_repo_scanner.py /path/to/base/dir
"""

import json
import os
import sys
from datetime import datetime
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
    # Common README filenames to check (case-insensitive)
    readme_patterns = [
        "README.md",
        "README.rst",
        "README.txt",
        "README",
        "readme.md",
        "Readme.md",
        "README.MD",
    ]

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

        # Get files changed in the last commit
        # Method 1: Get files from the commit's tree
        files_in_commit = []
        tree = last_commit.tree
        for item in tree.traverse():
            if item.type == "blob":
                files_in_commit.append(item.path)

        # Method 2: Get files that were modified/added/deleted in this specific commit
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
            # Initial commit - all files are "changed"
            files_changed = files_in_commit.copy()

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
            "files_in_last_commit": files_in_commit,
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


def scan_git_repositories(base_dir: str) -> list[dict]:
    """
    Main function to scan for Git repositories and extract information.

    Results are sorted by last commit date in descending order (newest first).

    Args:
        base_dir: Base directory to search for Git repositories

    Returns:
        List of dictionaries containing repository information,
        sorted by last commit date (newest first).
    """
    print(f"Scanning for Git repositories in: {base_dir}")

    # Find all Git repositories
    repos = find_git_repositories(base_dir)
    print(f"Found {len(repos)} Git repositories\n")

    results = []

    for repo_path in repos:
        print(f"Processing: {repo_path}")
        try:
            repo = Repo(str(repo_path))
            info = get_last_commit_info(repo)

            if info:
                results.append(info)

                # Print summary
                print(f"  Last Commit: {info['last_commit']['hex'][:8]}...")
                print(f"  Date: {info['last_commit']['date']}")
                print(f"  Files in commit: {len(info['files_in_last_commit'])}")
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
            print(f"  Error: {e}\n")

    # Sort by 'last_commit.date' in descending order (newest first)
    # ISO format strings are lexicographically sortable
    results.sort(key=lambda x: x["last_commit"]["date"], reverse=True)

    return results


if __name__ == "__main__":
    # Determine base directory from command line argument or use default
    if len(sys.argv) > 1:
        base_directory = sys.argv[1]
    else:
        base_directory = "."  # Current directory as default
        print("No directory specified. Using current directory.")

    try:
        results = scan_git_repositories(base_directory)

        # Save results to JSON
        output_file = "git_repos_info.json"
        with open(output_file, "w") as f:
            json.dump(results, f, indent=2, default=str)

        print(f"\nTotal repositories processed: {len(results)}")
        print(f"Results saved to {output_file}")

        # Print top 5 most recently updated repos
        if results:
            print("\nTop 5 Most Recently Updated Repositories:")
            for i, repo in enumerate(results[:5]):
                print(f"{i + 1}. {repo['repo_path']}")
                print(f"   Date: {repo['last_commit']['date']}")
                print(f"   Author: {repo['last_commit']['author']}")

    except FileNotFoundError as e:
        print(e)
        sys.exit(1)
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        sys.exit(1)
