"""Fill the local database with the simulated world.

    python scripts/seed.py                 # full size, seed 42, 8 weeks, into an empty database
    python scripts/seed.py --reset         # wipe the local database first
    python scripts/seed.py --small --seed 7

Afterwards the clock is at week 0. Record your baseline in docs/baseline.md, then advance.
"""

import argparse
import sys

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from dealdesk.config import get_settings
from dealdesk.seed.load import SeedError, load_world, reset
from dealdesk.seed.storylines import default_storylines
from dealdesk.seed.world import FULL, SMALL, build_world

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    parser.add_argument("--weeks", type=int, default=8, help="sim weeks to script (default 8)")
    parser.add_argument("--small", action="store_true", help="8 deals and 24 buyers, for dev")
    parser.add_argument("--reset", action="store_true", help="empty the database first")
    args = parser.parse_args()

    url = make_url(get_settings().database_url)
    if args.reset and url.host not in LOCAL_HOSTS:
        print(f"Refusing to reset {url.host!r}: --reset only works on a local database.")
        return 1

    world = build_world(
        seed=args.seed,
        weeks=args.weeks,
        size=SMALL if args.small else FULL,
        storylines=default_storylines(),
    )
    engine = create_engine(url)
    with Session(engine) as session:
        try:
            if args.reset:
                reset(session)
            counts = load_world(session, world)
        except SeedError as error:
            print(error)
            return 1
        session.commit()  # all or nothing: a failure above leaves the database untouched

    print(f"Seeded {url.database} (seed {args.seed}, {args.weeks} weeks):")
    for name, count in counts.items():
        print(f"  {name.replace('_', ' ')}: {count}")
    print("The clock is at week 0. Record your baseline in docs/baseline.md before advancing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
