"""Checks the score arithmetic. No AI, keys or internet needed."""

import itertools
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import sample  # noqa: E402
from services.match import (  # noqa: E402
    CREDIT,
    WEIGHTS,
    attach_evidence,
    score_match,
)

BETTER = {"missing": "partial", "partial": "matched"}


def need(group, status, must=False):
    return {"text": "x", "group": group, "status": status, "must_have": must}


def random_needs(chance):
    count = chance.randint(1, 12)
    return [
        need(chance.choice(list(WEIGHTS)), chance.choice(list(CREDIT))) for _ in range(count)
    ]


class ScoringTests(unittest.TestCase):
    def test_the_agreed_points(self):
        self.assertEqual(list(WEIGHTS.values()), [50, 30, 10, 10])
        self.assertEqual(CREDIT, {"matched": 1.0, "partial": 0.5, "missing": 0.0})

    def test_every_mix_of_whole_groups(self):
        for statuses in itertools.product(CREDIT, repeat=4):
            needs = [need(g, s) for g, s in zip(WEIGHTS, statuses, strict=True)]
            exact = sum(WEIGHTS[n["group"]] * CREDIT[n["status"]] for n in needs)
            with self.subTest(statuses=statuses):
                self.assertEqual(score_match(needs)["total"], int(exact + 0.5))

    def test_rules_that_must_always_hold(self):
        chance = random.Random(1)  # The same "random" cases every time
        for _ in range(500):
            needs = random_needs(chance)
            result = score_match(needs)
            total = result["total"]
            self.assertTrue(0 <= total <= 100)
            available = sum(g["available"] for g in result["groups"].values())
            self.assertAlmostEqual(available, 100)

            shuffled = chance.sample(needs, len(needs))
            self.assertEqual(score_match(shuffled)["total"], total)

            place = chance.randrange(len(needs))
            status = needs[place]["status"]
            if status in BETTER:
                improved = [dict(n) for n in needs]
                improved[place]["status"] = BETTER[status]
                self.assertGreaterEqual(score_match(improved)["total"], total)

    def test_all_or_nothing(self):
        for groups in range(1, 5):
            for chosen in itertools.combinations(WEIGHTS, groups):
                for status, expected in (("matched", 100), ("missing", 0)):
                    with self.subTest(chosen=chosen, status=status):
                        needs = [need(group, status) for group in chosen]
                        self.assertEqual(score_match(needs)["total"], expected)

    def test_must_haves_are_flagged_not_scored(self):
        plain = [need("education", "missing"), need("required_skills", "matched")]
        flagged = [need("education", "missing", True), need("required_skills", "matched")]
        self.assertEqual(score_match(plain), score_match(flagged))

    def test_nothing_to_score(self):
        with self.assertRaises(ValueError):
            score_match([])

    def test_ai_cannot_award_points_without_a_line(self):
        claimed = need("required_skills", "matched") | {"resume_line": 99}
        self.assertEqual(score_match(attach_evidence([claimed], ["one line"]))["total"], 0)

    def test_sample_scores(self):
        extras = list(sample.EXTRAS)
        self.assertEqual(score_match(sample.compare([]))["total"], 60)
        self.assertEqual(score_match(sample.compare(extras))["total"], 75)
        self.assertEqual(score_match(sample.compare(extras[::-1]))["total"], 75)
        for text, _, _, status, _ in sample.JUDGED:
            found = next(r for r in sample.compare([]) if r["text"] == text)
            self.assertEqual(found["status"], status)  # Every line number is real
        missing = {r["text"] for r in sample.compare([]) if r["status"] == "missing"}
        self.assertEqual(missing, {plan["requirement"] for plan in sample.PLANS})


if __name__ == "__main__":
    unittest.main()
