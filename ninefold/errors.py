"""Errors safe to show to Juno. They never include a vendor key."""


class NinefoldError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message
