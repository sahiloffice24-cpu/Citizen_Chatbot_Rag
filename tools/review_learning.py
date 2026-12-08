"""Review what citizens chose when the chatbot asked "Did you mean ...?".

    python -m tools.review_learning                 list candidate wordings, most chosen first
    python -m tools.review_learning --approve 1 3   teach wordings 1 and 3
    python -m tools.review_learning --min 2         only wordings chosen at least twice

A wording is a citizen's question plus the option they chose. Approving it stores it in
data/learned/approved_wordings.json: from then on the chatbot answers that wording as the
chosen question. Check each one: approve only if the chosen answer really answers it.
"None of these" questions are listed last: they need new approved content, not a wording.
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from app import learn
from app.questions import normalize


def read_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue  # a half-written line
    return events


def candidates(events: list[dict], minimum: int = 1) -> list[tuple[str, str, int, str | None]]:
    """(wording, chosen question, times chosen, its answer if known), not yet approved, most chosen first.
    A wording people chose different answers for is skipped: it is ambiguous."""
    done = learn.approved()
    chosen = Counter((normalize(e["asked"]), e["chose"]) for e in events if e.get("event") == "chose")
    targets = {(normalize(e["asked"]), e["chose"]): e["target"] for e in events
               if e.get("event") == "chose" and e.get("target")}
    answers_per_wording = Counter(w for w, _ in chosen)
    out = [(w, c, n, targets.get((w, c))) for (w, c), n in chosen.items()
           if n >= minimum and answers_per_wording[w] == 1 and w not in done and w != normalize(c)]
    return sorted(out, key=lambda t: (-t[2], t[0]))


def unanswered(events: list[dict]) -> list[tuple[str, int]]:
    return Counter(normalize(e["asked"]) for e in events if e.get("event") == "none").most_common()


def approve(picked: list[tuple[str, str, int, str | None]]) -> None:
    path = learn.APPROVED_PATH
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"wordings": []}
    for wording, same_as, count, target in picked:
        data["wordings"].append({"wording": wording, "same_as": same_as, "times_chosen": count,
                                 **({"target": target} if target else {}), "approved": time.strftime("%Y-%m-%d")})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", default=learn.log_path())
    parser.add_argument("--min", type=int, default=1, help="only wordings chosen at least this often")
    parser.add_argument("--approve", type=int, nargs="+", metavar="N", help="numbers from the list to teach")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    events = read_log(Path(args.log))
    found = candidates(events, args.min)
    if args.approve:
        bad = [n for n in args.approve if not 1 <= n <= len(found)]
        if bad:
            print(f"No such number: {bad}. Run without --approve to see the list.")
            return 1
        approve([found[n - 1] for n in args.approve])
        for n in args.approve:
            print(f"Taught: \"{found[n - 1][0]}\" -> \"{found[n - 1][1]}\"")
        return 0

    print(f"Wordings to review ({len(found)}):")
    for i, (wording, same_as, count, _) in enumerate(found, 1):
        print(f"{i:3}. \"{wording}\"  ->  \"{same_as}\"   (chosen {count}x)")
    missing = unanswered(events)
    print(f"\nQuestions with no answer yet ({len(missing)}) - need new approved content:")
    for wording, count in missing:
        print(f"     \"{wording}\"   ({count}x)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
