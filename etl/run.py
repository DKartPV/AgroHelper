"""Resume the initial import from files, validation or publication."""
import argparse

from sqlalchemy import text

from etl import load_core, load_staging, validate
from etl.db import engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true',
                        help='Import missing files, validate and commit the initial publication')
    args = parser.parse_args()
    if args.apply:
        load_staging.main()
        with engine.connect() as conn:
            states = set(conn.scalars(text("""
                SELECT status FROM system.import_batches WHERE status <> 'failed'
            """)))
        if states == {'pending'}:
            validate.main()
    load_core.run(apply=args.apply)


if __name__ == '__main__':
    main()
