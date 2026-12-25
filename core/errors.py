class dealError(Exception):
    """A problem the user can fix. The message is shown to them as is."""


class chainError(Exception):
    """Apirone does not answer. Nothing is lost: the same thing works later."""


class refusedError(chainError):
    """Apirone did answer, and the answer is no: invalid address, not enough money..."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class payoutFailed(Exception):
    """The payout was refused for good. The money did not move, another address can be used."""
