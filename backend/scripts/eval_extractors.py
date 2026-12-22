"""Score an extractor on the golden scenarios and save the report (SPEC §9).

    python scripts/eval_extractors.py                   # rules, dev and held-out sets
    python scripts/eval_extractors.py --set dev         # one set
    python scripts/eval_extractors.py --no-save         # print only

The report goes to docs/eval/YYYY-MM-DD-<extractor version>.md, for example
2026-12-23-rules_extractor.v2.md (today's real date: it records when the evaluation ran, which
has nothing to do with the sim clock). Running the same version twice in a day replaces that
report; a new version gets its own, so before and after stay side by side. The held-out set is
reported as numbers only.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from dealdesk.extract.evaluate import evaluate, render
from dealdesk.extract.golden import GOLDEN, BadScenario, load_set
from dealdesk.extract.rules import RuleExtractor

EXTRACTORS = {"rules": RuleExtractor}  # an LLM extractor joins here, if it's built (§8)
SETS = ("dev", "held_out")
REPORTS = Path(__file__).resolve().parents[2] / "docs" / "eval"  # the repo's docs/eval


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--extractor", choices=sorted(EXTRACTORS), default="rules")
    parser.add_argument("--set", choices=SETS, help="one set only (default: both)")
    parser.add_argument("--no-save", action="store_true", help="print the report, don't save it")
    args = parser.parse_args()

    extractor = EXTRACTORS[args.extractor]()
    try:
        results = [
            evaluate(extractor, load_set(GOLDEN / name), name)
            for name in ([args.set] if args.set else SETS)
        ]
    except BadScenario as exc:
        print(f"A golden scenario can't be used: {exc}")
        return 1

    report = render(results)
    print(report)
    if not args.no_save:
        REPORTS.mkdir(parents=True, exist_ok=True)
        path = REPORTS / f"{date.today().isoformat()}-{extractor.version}.md"
        path.write_text(report, encoding="utf-8")
        print(f"Saved to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
