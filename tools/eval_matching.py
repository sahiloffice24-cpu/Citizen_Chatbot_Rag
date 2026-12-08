"""Measure how well the chatbot understands questions worded in new ways.

    python -m tools.eval_matching            dev set
    python -m tools.eval_matching --test     held-out test set (report only, never tune on it)
    python -m tools.eval_matching -v         also list every miss
    python -m tools.eval_matching --keyword-only   without embeddings, to compare

Each answer is one of:
  correct  the right answer
  asked    the chatbot was not sure and asked back (a safe miss)
  wrong    a confident wrong answer (the dangerous kind)
For questions the chatbot must not answer, asking back or "out of scope" is correct.
"""
import argparse
import asyncio
import os
import sys

UNSURE = {"not_understood", "faq:did_you_mean", "did_you_mean", "out_of_scope"}


def family(guide: str | None) -> str | None:
    """Flows are named by their step; reduce them to the guide that starts them."""
    if not guide:
        return None
    if guide.startswith("flow:grievance"):
        return "register_complaint"
    if guide.startswith("flow:blood_donor"):
        return "blood_donor_register"
    if guide.startswith(("flow:city_idea", "flow:toilet_feedback")):
        return guide.split(":")[1]  # the guide's id is the flow's name
    if guide.startswith("flow:iec_material") or guide.startswith("flow:clarify"):
        return "not_understood"
    return guide


def grade(reply: dict, accept: set) -> str:
    guide = family(reply.get("answer_guide"))
    if guide in accept:
        return "correct"
    if not accept:
        # Must not answer: unsure replies and small talk ("hello") are fine.
        answered = guide and (guide.startswith(("faq:", "iec:")) or guide in KNOWN_GUIDES) and guide not in UNSURE
        return "wrong" if answered else "correct"
    return "asked" if guide in UNSURE else "wrong"


KNOWN_GUIDES: set = set()


def run(cases: list, verbose: bool = False) -> dict:
    from app import chat, embed, rag
    from tests import fake_api
    # Matching is measured, not the live API: API answers come from tests/fixtures/api,
    # as if a citizen is logged in (made-up profile). Nothing is called or submitted.
    chat.call_api = fake_api.call_api
    chat.citizen_profile = lambda: dict(fake_api.TEST_PROFILE)
    embed.warm_up()
    KNOWN_GUIDES.update(g["id"] for g in rag.load_guides())
    counts = {"correct": 0, "asked": 0, "wrong": 0}
    misses = []
    for message, accept in cases:
        reply = asyncio.run(chat.process_chat(message))
        result = grade(reply, accept)
        counts[result] += 1
        if result != "correct":
            misses.append((result, message, reply.get("answer_guide"), sorted(accept) or ["(no answer)"]))
    total = len(cases)
    if verbose:
        for result, message, got, want in sorted(misses):
            print(f"  {result.upper():6} {message!r}: got {got}, want {', '.join(want[:3])}")
    return {"total": total, **counts, "misses": misses}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="the held-out test set")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--keyword-only", action="store_true", help="without matching by meaning (embeddings)")
    args = parser.parse_args(argv)
    os.environ["LEARN_LOG_PATH"] = ""
    os.environ["EMBED_ENABLED"] = "false" if args.keyword_only else "true"
    os.environ["IEC_LOG_PATH"] = ""
    sys.stdout.reconfigure(encoding="utf-8")
    from tests.eval_questions import DEV, TEST
    name, cases = ("TEST", TEST) if args.test else ("DEV", DEV)
    r = run(cases, args.verbose)
    t = r["total"]
    print(f"{name}: {t} questions  correct {r['correct']} ({r['correct']/t:.0%})  "
          f"asked back {r['asked']} ({r['asked']/t:.0%})  WRONG {r['wrong']} ({r['wrong']/t:.0%})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
