import json
from collections.abc import Mapping
from typing import Any

from tests.solution_support import SOURCE

FILE = "InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json"
FLOW = SOURCE / "Workflows" / FILE
WAIT = "Wait_for_approval"
ENTERED = "user-ap-clerk-1@example.invalid"
OTHER = "user-ap-approver-1@example.invalid"


def load_flow() -> Any:
    return json.loads(FLOW.read_text(encoding="utf-8"))


def definition() -> Any:
    return load_flow()["properties"]["definition"]


def invoice(cents: object = 250000, entered: object = ENTERED) -> Mapping[str, object]:
    return {
        "tzk_invoiceid": "invoice-1",
        "tzk_name": "INV-1",
        "tzk_amountcents": cents,
        "tzk_enteredby": entered,
    }


def answer(outcome: str, email: str = OTHER) -> Mapping[str, object]:
    response = {"responder": {"email": email}, "responseDate": "2026-01-05"}
    return {"outcome": outcome, "responses": [response]}
