TARGET_DIR="$HOME/Desktop/External_Projects/AI"
echo "Starting Python library update in $TARGET_DIR ..."
python "$HOME/Desktop/External_Projects/Jet_Projects/jet_notes/python_scripts/git_pull_all_repos.py" "$TARGET_DIR" --check-safety
source /Users/jethroestrada/Desktop/External_Projects/Jet_Projects/jet_notes/jethro/editable_packages/update-editable-packages.sh

# Other examples

# python "$HOME/Desktop/External_Projects/Jet_Projects/jet_notes/python_scripts/git_pull_all_repos.py" "$TARGET_DIR" --check-safety --only-failed

# python "$HOME/Desktop/External_Projects/Jet_Projects/jet_notes/python_scripts/git_pull_all_repos.py" "$TARGET_DIR/curated" --check-safety
