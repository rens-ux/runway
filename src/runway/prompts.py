"""Prompt text Runway adds to requests."""

from __future__ import annotations


def budget_hint(tokens: int) -> str:
    """Instruction added to the system prompt, telling the model its budget."""
    return (
        f"You have about {tokens} tokens for your answer. Plan it so it covers the "
        "whole point and ends naturally within that budget. Be concise rather than "
        "incomplete."
    )


def part_prompt(so_far: str, remaining: int, cap: int) -> str:
    """Asks for the next part of the answer. Sent as a user turn, never as an assistant prefill."""
    if not so_far:
        return (
            f"Answer the question above. The whole answer must fit in {remaining} tokens, so plan it and be "
            f"concise. Write at most {cap} tokens in this part. If the answer is complete within that, end it there."
        )
    return (
        "Here is your answer so far, inside the tags.\n\n"
        f"<answer_so_far>\n{so_far}\n</answer_so_far>\n\n"
        f"You have {remaining} tokens left for the rest of the whole answer. Continue exactly where it stops "
        "(continue the same word or sentence if it is cut mid-way), without repeating anything. Write at most "
        f"{cap} tokens in this part. Shorten the points still to come if needed, so the whole answer fits in the "
        "tokens left. Output only the continuation."
    )


