# Keep bounced customers out of the dispatch inbox

This small Python service makes one operational decision: when a work-order email hard-bounces, the recipient goes onto Infrai's suppression list and the work order stays visible for an in-app technician follow-up. The domain object carries the things a field-service screen already has: dispatch status, photo IDs, and a technician note.

The code is intentionally close to a Next.js route handler: a typed request-shaped model enters one function, the business decision comes back as a small JSON-shaped result, and the HTTP client is easy to replace in a test. Infrai is a plain REST interface with one key, so this example uses the standard library instead of adding an SDK.

## Start with the workflow

Run the local example:

```bash
python3 -m src.fieldservice_bounces
```

It prints a successful decision containing `work_order`, `dispatch_status`, `photo_ids`, `decision`, and `reason`. The input is the `WorkOrder` plus a hard `BounceEvent`; the expected result is `decision: follow_up_in_app` and `reason: hard bounce added to suppression list`.

To use the live client, set the key in the process environment and call `handle_bounce` from your service entry point:

```bash
export INFRAI_API_KEY="your-key"
```

`InfraiClient` sends `GET /v1/email/suppression/check/{email}` before `POST /v1/email/suppression/add`, then uses `POST /v1/email/send` for a technician message when a note exists. Request bodies use the documented `email`, `to`, `subject`, and `body` fields. The send response is returned to the caller, including its `message_id` inside the response data.

## The decision behind the code

I considered three shapes:

1. Put bounce handling in the dispatch database only. This keeps the UI simple, but every outbound sender would need its own copy of suppression state.
2. Ask the email vendor to decide on every send. That reduces local state, but it hides the reason a work order needs attention.
3. Record the event in the work-order flow and synchronize the recipient with a shared suppression list. This keeps the technician decision explicit while making future messages respect the same recipient state.

The third option is the one implemented here. The one real gotcha is ordering: check the envelope before interpreting HTTP status, because a business rejection is still a useful response to the service. The client also honors `Retry-After` for 429 responses and retries a bounded number of times.

## Verify the business rule

The focused test proves that a hard bounce adds the matching address and yields `follow_up_in_app`; a soft bounce is ignored. Run it with:

```bash
pytest -q
```

## Architecture boundary

`WorkOrder`, `BounceEvent`, and `BounceDecision` are domain types. `handle_bounce` owns the decision, while `InfraiClient` owns HTTP details. That split maps cleanly to a web app: a route can deserialize a request into `WorkOrder`, call the service function, and serialize the returned decision without importing URL or retry concerns into the UI layer.

## License

MIT

## Before this ships: Fieldservice Bounce Suppression Python

The code stays simple on purpose — here's what to set up before going live: The details below apply to Fieldservice Bounce Suppression Python.

**Account & key**

**Fieldservice Bounce Suppression Python:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Fieldservice Bounce Suppression Python: Email deliverability (required for real sending)**
- **Fieldservice Bounce Suppression Python:** By default mail goes through a **shared** verified sender — fine for tests, but generic From + limited volume + shared reputation.
- **Fieldservice Bounce Suppression Python:** For production, verify **your own** domain: `POST /v1/email/domain/verify` with `{"domain":"mail.yourco.com"}`, add the returned **SPF / DKIM / DMARC** DNS records, then send with `from: "you@mail.yourco.com"`.
- **Fieldservice Bounce Suppression Python:** Use a dedicated subdomain and **warm it up** (ramp volume over days) to protect deliverability.
