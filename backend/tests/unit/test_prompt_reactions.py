"""Evidence reactions mark facts in the fact list and never name them in the reaction text."""

import re

from src.case_engine import CaseEngine
from src.llm.few_shot_examples import FEW_SHOT_EXAMPLES, render_few_shot_examples
from src.llm.prompt_synthesizer import build_prompt

KNOWLEDGE = [
    {"fact_id": "fact_017", "reveal_level": 0, "statement": "Secret that stays hidden."},
    {"fact_id": "fact_028", "reveal_level": 0, "statement": "Secret the evidence releases."},
    {"fact_id": "fact_025", "reveal_level": 0, "statement": "An ordinary known fact."},
]
REQUEST = {
    "suspect_id": "suspect_002",
    "player_message": "Explain this.",
    "authorized_fact_ids": ["fact_017", "fact_028", "fact_025"],
    "presented_clue_ids": ["clue_015"],
    "revision": 1,
}


def _reaction(is_repeat=False):
    return {
        "clue_id": "clue_015",
        "reaction_type": "acknowledge",
        "reveal_fact_ids": ("fact_028",),
        "conceal_fact_ids": ("fact_017",),
        "is_repeat": is_repeat,
    }


def _prompt(reaction):
    return build_prompt(
        REQUEST,
        knowledge=KNOWLEDGE,
        reactions=(reaction,),
        concealed_fact_ids=("fact_017", "fact_028"),
    )


def _line(prompt, fact_id):
    return next(line for line in prompt.splitlines() if line.startswith(f"[{fact_id}]"))


def test_released_fact_is_marked_admit_and_others_stay_secret():
    prompt = _prompt(_reaction())
    assert "(ADMIT" in _line(prompt, "fact_028") and "(SECRET" not in _line(prompt, "fact_028")
    assert "(SECRET" in _line(prompt, "fact_017")
    assert "(" not in _line(prompt, "fact_025")


def test_reaction_text_names_no_fact_by_id_or_wording():
    prompt = _prompt(_reaction())
    block = prompt.split("[YOUR REACTION TO THE PRESENTED EVIDENCE]")[1].split("[DIALOGUE HISTORY")[0]
    assert not re.search(r"fact_\d{3}", block)
    assert "Secret the evidence releases." not in block
    assert "marked ADMIT" in block and "marked SECRET" in block


def test_repeated_one_time_reaction_admits_nothing():
    prompt = _prompt(_reaction(is_repeat=True))
    assert "(ADMIT" not in prompt
    assert "(SECRET" in _line(prompt, "fact_028")


def test_few_shot_examples_are_not_about_the_case():
    case = CaseEngine.load("case_001").case
    for example in FEW_SHOT_EXAMPLES:
        output = example["assistant_output"]
        assert not any(case.has_fact(f) for f in output["cited_fact_ids"])
        assert not any(case.has_clue(c) for c in output["cited_clue_ids"])
    assert "footsteps" not in render_few_shot_examples()
