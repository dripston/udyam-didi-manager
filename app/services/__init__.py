class BusinessRuleError(Exception):
    """A request that breaks one of the seller's limits. The message is safe to say aloud."""


class NeedsSellerApproval(Exception):
    """Allowed only if the seller agrees. The message is safe to tell the customer.
    The approval request it created is kept even though the order itself is not placed."""

    commit_before_raise = True

    def __init__(self, message: str, issue_id: int):
        super().__init__(message)
        self.issue_id = issue_id
