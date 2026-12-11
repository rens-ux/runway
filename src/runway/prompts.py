"""Prompt text Runway adds to requests."""

from __future__ import annotations


def budget_hint(tokens: int) -> str:
    """Instruction added to the system prompt, telling the model its budget."""
    return (
        f"You have about {tokens} tokens for your answer. Plan it so it covers the "
        "whole point and ends naturally within that budget. Be concise rather than "
        "incomplete."
    )


def plan_prompt(budget: int, cap: int) -> str:
    """Asks for a short plan of the answer, with a word budget per point. The plan is not shown to the client."""
    return (
        f"Before you answer the question above, make a short plan. The whole answer must fit in {budget} tokens. "
        "List the points the answer will cover, one line per point, and give each point a word budget so that all "
        f"points together fit. Output only the plan, at most {cap} tokens. Do not answer yet."
    )


def part_prompt(so_far: str, remaining: int, cap: int, plan: str = "") -> str:
    """Asks for the next part of the answer. Sent as a user turn, never as an assistant prefill."""
    plan_block = f"Your plan for the answer:\n<plan>\n{plan}\n</plan>\n\n" if plan else ""
    if not so_far:
        return (
            plan_block
            + f"Write the answer now, following the plan. The whole answer must fit in {remaining} tokens. "
            f"Write at most {cap} tokens in this part. If the answer is complete within that, end it there."
        )
    return (
        plan_block
        + "Here is your answer so far, inside the tags.\n\n"
        f"<answer_so_far>\n{so_far}\n</answer_so_far>\n\n"
        f"You have {remaining} tokens left for the rest of the whole answer. Continue exactly where it stops "
        "(continue the same word or sentence if it is cut mid-way), without repeating anything. Write at most "
        f"{cap} tokens in this part. Keep to the plan's word budget for the points still to come, so the whole "
        "answer fits in the tokens left. Output only the continuation."
    )
