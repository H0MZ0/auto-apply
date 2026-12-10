"""Run one structured internship matching request using llama.cpp and Qwen2.5."""

import argparse
import json
import subprocess
from pathlib import Path
from typing import TypedDict


class Match(TypedDict):
    score: int
    matching_skills: list[str]
    missing_skills: list[str]


PROFILE_SKILLS = {"Python", "Docker"}
REQUIRED_SKILLS = {"Python", "Docker", "Git"}
SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "minimum": 0, "maximum": 100},
        "matching_skills": {"type": "array", "items": {"enum": sorted(REQUIRED_SKILLS)}},
        "missing_skills": {"type": "array", "items": {"enum": sorted(REQUIRED_SKILLS)}},
    },
    "required": ["score", "matching_skills", "missing_skills"],
    "additionalProperties": False,
}
PROMPT = (
    "<|im_start|>system\n"
    "Match an internship against the supplied candidate skills. Return a JSON object with "
    "a skill-fit score from 0 to 100, matching_skills (required skills the candidate has), "
    "and missing_skills (required skills the candidate lacks). Use each required skill once."
    "<|im_end|>\n<|im_start|>user\n"
    f"Candidate skills: {', '.join(sorted(PROFILE_SKILLS))}. "
    "Internship: paid, five-month backend role, remote from Morocco. "
    f"Required skills: {', '.join(sorted(REQUIRED_SKILLS))}."
    "<|im_end|>\n<|im_start|>assistant\n"
)


def parse_match(output: str) -> Match:
    data = json.loads(output.rstrip().removesuffix(" [end of text]"))
    if not isinstance(data, dict) or data.keys() != SCHEMA["properties"].keys():
        raise ValueError("Expected a score and two skill lists")

    score = data["score"]
    if type(score) is not int or not 0 <= score <= 100:
        raise ValueError("Expected an integer score from 0 to 100")

    matching = data["matching_skills"]
    missing = data["missing_skills"]
    for skills, expected in (
        (matching, REQUIRED_SKILLS & PROFILE_SKILLS),
        (missing, REQUIRED_SKILLS - PROFILE_SKILLS),
    ):
        if (
            not isinstance(skills, list)
            or not all(isinstance(skill, str) for skill in skills)
            or len(skills) != len(expected)
            or set(skills) != expected
        ):
            raise ValueError("Skill lists must agree with the candidate and job facts")

    return {"score": score, "matching_skills": matching, "missing_skills": missing}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("llama_completion", type=Path, help="Path to the llama-completion executable")
    parser.add_argument("model", type=Path, help="Path to a local Qwen2.5 Instruct GGUF file")
    args = parser.parse_args()

    try:
        result = subprocess.run(
            [
                str(args.llama_completion.resolve()),
                "--model", str(args.model.resolve()),
                "--no-conversation",
                "--no-display-prompt",
                "--color", "off",
                "--n-gpu-layers", "0",
                "--ctx-size", "1024",
                "--threads", "2",
                "--predict", "128",
                "--temp", "0",
                "--json-schema", json.dumps(SCHEMA),
                "--prompt", PROMPT,
            ],
            stdout=subprocess.PIPE,
            text=True,
            check=True,
            timeout=90,
        )
        match = parse_match(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        parser.exit(1, f"Local matching failed: {exc}\n")

    print(json.dumps(match))


if __name__ == "__main__":
    main()
