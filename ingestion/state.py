"""Local equivalent of an AWS Glue Job Bookmark: tracks which raw files have
already been ingested so re-running the job doesn't reprocess files or
duplicate bronze output. In real Glue this is the built-in Job Bookmarks
feature (`--job-bookmark-option job-bookmark-enable`), backed by a managed
state store; here it's a flat JSON file listing processed file paths.
"""

import glob
import json
import os


def load_bookmark(bookmark_path):
    if not bookmark_path or not os.path.exists(bookmark_path):
        return set()
    with open(bookmark_path) as f:
        return set(json.load(f))


def mark_processed(bookmark_path, file_paths):
    processed = load_bookmark(bookmark_path)
    processed.update(file_paths)
    os.makedirs(os.path.dirname(bookmark_path), exist_ok=True)
    with open(bookmark_path, "w") as f:
        json.dump(sorted(processed), f, indent=2)


def find_new_files(raw_dir, bookmark_path, pattern="**/events_*.*"):
    all_files = sorted(glob.glob(os.path.join(raw_dir, pattern), recursive=True))
    processed = load_bookmark(bookmark_path)
    return [f for f in all_files if f not in processed]
