"""Compare a complete pytest JUnit report with the reviewed Phase 1 results."""
import json
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree


def outcomes(report):
    results = {}
    for case in ElementTree.parse(report).iter("testcase"):
        name = case.get("classname", "") + "::" + case.attrib["name"]
        status = next((tag for tag in ("error", "failure", "skipped") if case.find(tag) is not None), "pass")
        if name in results:
            raise ValueError(f"Duplicate result or teardown error for {name}")
        results[name] = status
    if not results:
        raise ValueError("No test cases found")
    return results


def compare(report):
    expected = json.loads(Path(__file__).with_name("backend.json").read_text())
    actual = outcomes(report)
    problems = 0
    for name in sorted(expected.keys() | actual.keys()):
        before = expected.get(name, "new")
        after = actual.get(name, "missing")
        if before == after:
            continue
        print(f"{before} -> {after}  {name}")
        if after != "pass":
            problems += 1
    print(f"{len(actual)} results, {dict(Counter(actual.values()))}")
    print(f"{problems} regressions or missing cases. Known failures still fail pytest.")
    return int(bool(problems))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python scripts/regression/compare.py BACKEND.xml")
    sys.exit(compare(sys.argv[1]))
