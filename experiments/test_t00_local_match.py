import json
import unittest

from experiments.t00_local_match import parse_match


class LocalMatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.match = {
            "score": 67,
            "matching_skills": ["Python", "Docker"],
            "missing_skills": ["Git"],
        }

    def test_accepts_a_match_grounded_in_the_sample(self) -> None:
        self.assertEqual(parse_match(json.dumps(self.match)), self.match)

    def test_accepts_llama_completion_end_marker(self) -> None:
        self.assertEqual(parse_match(f"{json.dumps(self.match)} [end of text]\n\n"), self.match)

    def test_rejects_invalid_scores(self) -> None:
        for score in (True, 67.0, -1, 101):
            with self.subTest(score=score), self.assertRaises(ValueError):
                parse_match(json.dumps({**self.match, "score": score}))

    def test_rejects_unsupported_skill_claims(self) -> None:
        for skills in (["Python", "Git"], ["Python", "Python"], ["Python"], ["Python", "Java"]):
            with self.subTest(skills=skills), self.assertRaises(ValueError):
                parse_match(json.dumps({**self.match, "matching_skills": skills}))

    def test_rejects_malformed_or_unexpected_output(self) -> None:
        for output in ('{"score":', '[]', json.dumps({**self.match, "extra": "value"})):
            with self.subTest(output=output), self.assertRaises(ValueError):
                parse_match(output)
