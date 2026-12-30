"""What a metered model call returns, and how it is reserved and settled in the shared ledger."""
import copy
from dataclasses import dataclass
import time

from pydantic import BaseModel

from app.spending.ledger import BudgetDenied, Charge


@dataclass(frozen=True)
class ModelResult:
    status: str
    value: BaseModel | None
    usage: dict


class JobBudget:
    """One job's model calls: each is reserved before it is sent."""
    def __init__(self, job, seconds=30):
        self.job, self.seconds = job, seconds

    @property
    def cancelled(self):
        return self.job.cancelled

    def reserve_spend(self, amount):
        try:
            attempt = self.job.reserve('model', Charge(amount), self.seconds)
        except BudgetDenied:
            return None
        return _Reservation(attempt)


class _Reservation:
    def __init__(self, attempt):
        self.attempt, self.started, self.sent = attempt, time.monotonic(), False

    def record(self, usage):
        self.attempt.record(usage)

    def dispatch(self):
        self.attempt.dispatch()
        self.sent = True

    def commit(self, actual):
        try:
            self.attempt.complete(actual, time.monotonic() - self.started)
        except BudgetDenied:
            self.attempt.ledger.recover()
            raise

    def release(self):
        self.attempt.release()


def _schema(output):
    schema = copy.deepcopy(output.model_json_schema())
    def strict(node):
        if isinstance(node, dict):
            node.pop('default', None)
            if node.get('type') == 'object':
                node['additionalProperties'] = False
                node['required'] = list(node.get('properties', {}))
            for v in node.values():
                strict(v)
        elif isinstance(node, list):
            for v in node:
                strict(v)
    strict(schema)
    return schema
