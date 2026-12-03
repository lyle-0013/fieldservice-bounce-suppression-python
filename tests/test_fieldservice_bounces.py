from fieldservice_bounces import BounceEvent, InfraiClient, WorkOrder, handle_bounce


class FakeClient(InfraiClient):
    def __init__(self, suppressed: bool = False):
        self.suppressed = suppressed
        self.added = []

    def suppression_check(self, email: str) -> bool:
        return self.suppressed

    def suppression_add(self, email: str):
        self.added.append(email)
        return {"ok": True}


def test_hard_bounce_suppresses_recipient_and_routes_follow_up():
    client = FakeClient()
    order = WorkOrder("WO-1042", "driver@example.com", "dispatched", ("photo-1",))

    result = handle_bounce(order, BounceEvent("driver@example.com", hard=True), client)

    assert result.action == "follow_up_in_app"
    assert result.reason == "hard bounce added to suppression list"
    assert client.added == ["driver@example.com"]

def test_soft_bounce_does_not_change_suppression():
    client = FakeClient()
    order = WorkOrder("WO-1042", "driver@example.com", "dispatched")

    result = handle_bounce(order, BounceEvent("driver@example.com", hard=False), client)

    assert result.action == "ignore"
    assert client.added == []
