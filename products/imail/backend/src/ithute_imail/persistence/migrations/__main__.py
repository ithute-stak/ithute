import argparse
import os

from ...configuration import _database_name, _required
from . import migrate


def main():
    parser = argparse.ArgumentParser(description="Manage the dedicated iMail database")
    parser.add_argument("action", choices=("upgrade", "rollback-empty"))
    args = parser.parse_args()
    url = _required(os.environ, "IMAIL_DATABASE_URL")
    platform = os.getenv("DATABASE_URL")
    if platform and _database_name(url) == _database_name(platform):
        parser.error("iMail requires a separate PostgreSQL database")
    migrate(url, rollback_empty=args.action == "rollback-empty")


if __name__ == "__main__":
    main()
