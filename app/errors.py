"""
app/errors.py
Failures that a person should hear about, in words that say what to do next.
"""


class ProofcrowError(Exception):
    """
    A failure with a message meant for the person using Proofcrow.

    status is the HTTP status the service answers with, and code is a short
    fixed name that programs can rely on.
    """

    def __init__(self, message: str, status: int = 500, code: str = "internal_error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code

    def as_dict(self) -> dict:
        """The shape OpenAI-compatible apps read error messages from."""
        kind = "invalid_request_error" if self.status < 500 else "server_error"
        return {"error": {"message": self.message, "type": kind, "code": self.code}}
