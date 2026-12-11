"""Prompt text Runway adds to requests."""

from __future__ import annotations


def budget_hint(tokens: int) -> str:
    """Instruction added to the system prompt, telling the model its budget."""
    return (
        f"You have about {tokens} tokens for your answer. Plan it so it covers the "
        "whole point and ends naturally within that budget. Be concise rather than "
        "incomplete."
    )


def continuation_prompt(partial: str, tokens: int) -> str:
    """Asks the model to finish a cut-off answer. Sent as a user turn, not a prefill."""
    return (
        "Your previous answer was cut off by the length limit. The partial answer is "
        "inside the tags below.\n\n"
        f"<partial_answer>\n{partial}\n</partial_answer>\n\n"
        "Write only the rest of the answer. Start exactly where the partial answer "
        "stops (continue the same word or sentence if it is cut mid-way), do not "
        "repeat anything, and finish the last point completely in as few words as "
        f"possible, using at most {tokens} tokens. Output nothing else."
    )


