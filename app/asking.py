"""
app/asking.py
What every request to the service has in common.
"""

from pydantic import BaseModel, model_validator


class Request(BaseModel):
    """The body of a request. Halves of characters, which apps leave behind when they cut a text inside an emoji, are taken out."""

    @model_validator(mode="before")
    @classmethod
    def _whole_characters(cls, given):
        return whole(given)


def whole(given):
    """The same with every text cleaned, however deep it lies. Nothing after this could store or send half a character."""
    if isinstance(given, str):
        return given if given.isascii() else given.encode("utf-16", "surrogatepass").decode("utf-16", "ignore")
    if isinstance(given, list):
        return [whole(each) for each in given]
    if isinstance(given, dict):
        return {whole(key): whole(value) for key, value in given.items()}
    return given
