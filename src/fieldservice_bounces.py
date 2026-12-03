"""Hard-bounce handling for a field-service work order."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    """An API envelope reported a business result that was not successful."""

    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiClient:
    """Small standard-library client for the suppression and email endpoints."""

    def __init__(
        self,
        key: str | None = None,
        opener: Callable[..., Any] = urlopen,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.key = key or os.environ.get("INFRAI_API_KEY", "")
        if not self.key:
            raise ValueError("INFRAI_API_KEY is required")
        self.opener = opener
        self.sleeper = sleeper
        self.base_url = "https://api.infrai.cc"

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        query: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        if query:
            url = f"{url}?{urlencode(query)}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            url,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/json",
            },
        )
        for attempt in range(3):
            try:
                response = self.opener(request, timeout=15)
                status = getattr(response, "status", 200)
                raw = response.read()
            except HTTPError as error:
                status = error.code
                raw = error.read()
                if status == 429 and attempt < 2:
                    retry_after = error.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after else 2**attempt
                    self.sleeper(delay)
                    continue
                if status >= 500:
                    raise RuntimeError(f"Infrai transport status {status}") from error
            except URLError as error:
                raise RuntimeError("Infrai transport request failed") from error
            envelope = json.loads(raw.decode("utf-8"))
            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(error.get("code", "REQUEST_REJECTED"), error, status)
            return envelope
        raise RuntimeError("Infrai request retry limit reached")

    def suppression_check(self, email: str) -> bool:
        result = self._request("GET", f"/v1/email/suppression/check/{quote(email, safe='')}")
        data = result.get("data") or {}
        return bool(data.get("suppressed", data.get("exists", False)))

    def suppression_add(self, email: str) -> dict[str, Any]:
        return self._request("POST", "/v1/email/suppression/add", {"email": email})

    def send_follow_up(self, email: str, subject: str, body: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/v1/email/send",
            {"to": email, "subject": subject, "body": body},
        )


@dataclass(frozen=True)
class WorkOrder:
    work_order_id: str
    customer_email: str
    dispatch_status: str
    photo_ids: tuple[str, ...] = field(default_factory=tuple)
    technician_note: str = ""


@dataclass(frozen=True)
class BounceEvent:
    email: str
    hard: bool


@dataclass(frozen=True)
class BounceDecision:
    action: str
    work_order_id: str
    reason: str


def handle_bounce(
    work_order: WorkOrder,
    event: BounceEvent,
    client: InfraiClient,
) -> BounceDecision:
    """Suppress a hard bounce and preserve a visible technician follow-up decision."""
    if not event.hard:
        return BounceDecision("ignore", work_order.work_order_id, "soft bounce")
    if event.email.casefold() != work_order.customer_email.casefold():
        return BounceDecision("ignore", work_order.work_order_id, "email does not belong to work order")
    if client.suppression_check(event.email):
        return BounceDecision("follow_up_in_app", work_order.work_order_id, "already suppressed")
    client.suppression_add(event.email)
    return BounceDecision("follow_up_in_app", work_order.work_order_id, "hard bounce added to suppression list")


def send_technician_follow_up(work_order: WorkOrder, client: InfraiClient) -> dict[str, Any]:
    """Send the internal follow-up only when a real technician note is available."""
    if not work_order.technician_note:
        return {"sent": False, "reason": "no technician note"}
    return {
        "sent": True,
        "email": client.send_follow_up(
            work_order.customer_email,
            f"Work order {work_order.work_order_id} needs follow-up",
            work_order.technician_note,
        ),
    }


def demo_payload() -> dict[str, Any]:
    """Return the domain-shaped result used by the runnable example."""
    order = WorkOrder("WO-1042", "customer@example.com", "dispatched", ("photo-1",), "Call customer from dispatch console.")
    return {
        "work_order": order.work_order_id,
        "dispatch_status": order.dispatch_status,
        "photo_ids": list(order.photo_ids),
        "decision": "follow_up_in_app",
        "reason": "hard bounce added to suppression list",
    }


if __name__ == "__main__":
    print(json.dumps(demo_payload(), indent=2))
