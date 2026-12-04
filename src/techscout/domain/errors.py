class DomainError(Exception):
    pass


class ProfileNotConfirmed(DomainError):
    pass


class InterpretationUnavailable(DomainError):
    pass


class ClarificationRequired(DomainError):
    pass


class IdempotencyConflict(DomainError):
    pass


class MissingBudget(DomainError):
    pass
