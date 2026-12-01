"""Protocol policies: states and allowed effects. No I/O or ambient clock."""
from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    PARKING = "parking"
    EVENT = "event"


class State(StrEnum):
    REQUESTED = "requested"
    ACTIVE = "active"
    CLOSED = "closed"
    ISSUED = "issued"
    CHECKED_IN = "checked_in"


class Action(StrEnum):
    START = "start"
    CLOSE = "close"
    CHECKIN = "checkin"
    REPLACE = "replace"
    INSPECT = "inspect"


class Rejected(Exception):
    def __init__(self, status: int, error: str, code: str = "request_rejected"):
        super().__init__(error)
        self.status, self.error, self.code = status, error, code


def need(ok, status, error, code="request_rejected"):
    if not ok:
        raise Rejected(status, error, code)


@dataclass(frozen=True)
class Effect:
    next_state: State
    event: str
    ticket: str = "none"


class Parking:
    initial = Effect(State.REQUESTED, "Entrada solicitada")
    transitions = {
        (State.REQUESTED, Action.START): Effect(State.ACTIVE, "Entrada confirmada", "issue"),
        (State.ACTIVE, Action.REPLACE): Effect(State.ACTIVE, "Ticket substituído", "replace"),
        (State.ACTIVE, Action.CLOSE): Effect(State.CLOSED, "Saída confirmada"),
    }


class Event:
    initial = Effect(State.ISSUED, "Credencial emitida", "issue")
    transitions = {(State.ISSUED, Action.CHECKIN): Effect(State.CHECKED_IN, "Check-in confirmado")}


POLICIES = {Kind.PARKING: Parking, Kind.EVENT: Event}


def decide(kind: Kind, state: State, action: Action) -> Effect:
    if kind == Kind.EVENT and state == State.CHECKED_IN and action == Action.CHECKIN:
        raise Rejected(409, "Esta credencial já foi usada. Nenhum segundo check-in foi registrado.", "already_checked_in")
    effect = POLICIES[kind].transitions.get((state, action))
    need(effect, 409, "A operação não está no estado necessário para esta ação.", "invalid_transition")
    return effect
