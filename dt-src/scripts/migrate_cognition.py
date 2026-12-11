"""Backfill one exported or local workspace's legacy knowledge identifiers and reviews."""

import argparse
from pathlib import Path

from deeptutor.services.cognition.migration import migrate_workspace_cognition, read_path_catalog
from deeptutor.services.storage.sqlite_conn import open_sqlite


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument(
        "--mastery-db", type=Path, help="The corresponding mastery.sqlite3 for this same workspace"
    )
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("The workspace chat database does not exist")
    if args.mastery_db and not args.mastery_db.is_file():
        parser.error("The specified Mastery database does not exist")
    catalog = read_path_catalog(args.mastery_db)
    with open_sqlite(args.db) as conn:
        count = migrate_workspace_cognition(
            conn, user_id=args.user, workspace_id=args.workspace, path_catalog=catalog
        )
    print(f"Updated {count} practice entries.")


if __name__ == "__main__":
    main()
