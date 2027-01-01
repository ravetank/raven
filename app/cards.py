"""
app/cards.py
Picks the graphics card a model runs on, or the processor when there is none.
"""

import logging

log = logging.getLogger("proofcrow")


def hush() -> None:
    """
    Loading a model prints a bar for its weights, and that nobody is signed in
    to Hugging Face, in the middle of someone's first answer. A download still
    shows how far it is.
    """
    from huggingface_hub.utils import are_progress_bars_disabled, enable_progress_bars
    from huggingface_hub.utils import logging as hub
    from transformers.utils import logging as transformers

    off = are_progress_bars_disabled()
    transformers.disable_progress_bar()  # this turns off both
    if not off:
        enable_progress_bars()
    hub.set_verbosity_error()


def pick(wanted: str, what: str, setting: str) -> str:
    """
    The wanted device when this PC has it. Otherwise the graphics card with the
    most free memory, or the processor when there is none. `what` and `setting`
    are for the message that says so.
    """
    import torch

    cards = range(torch.cuda.device_count() if torch.cuda.is_available() else 0)
    if wanted and not wanted.startswith("cuda"):
        return wanted
    number = wanted.partition(":")[2] or "0"
    if wanted and number.isdigit() and int(number) in cards:
        return f"cuda:{number}"
    room = {card: torch.cuda.mem_get_info(card)[0] for card in cards}
    best = f"cuda:{max(room, key=room.get)}" if room else "cpu"
    if wanted:
        log.warning(
            "%s is set to %s, but Proofcrow sees %d graphics card(s). It runs on %s%s. Set %s in settings.toml.",
            what, wanted, len(cards), "the processor" if best == "cpu" else best,
            ", which is slower" if best == "cpu" else "", setting,
        )
    return best
