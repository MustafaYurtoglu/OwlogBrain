"""Process exit codes for the Phase 1 CLI."""


class Exit:
    OK = 0
    USAGE = 1
    STUB = 2
    SECRET = 3
    PATH = 4
    UNREGISTERED = 5
    INDEX = 6


class OwlogError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
