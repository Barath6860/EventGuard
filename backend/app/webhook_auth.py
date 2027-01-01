from fastapi import HTTPException, Request
from fastapi.routing import APIRoute

from backend.app.limits import bounded_body
from backend.app.runtime import in_cloud
from source import webhook


def authentication_error():
    return HTTPException(401, "Webhook authentication failed.")


class SignedWebhookRoute(APIRoute):
    """Authenticate the raw request before FastAPI's normal request handler."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def verified(request: Request):
            timestamps = request.headers.getlist(webhook.TIMESTAMP_HEADER)
            signatures = request.headers.getlist(webhook.SIGNATURE_HEADER)
            if len(timestamps) != 1 or len(signatures) != 1:
                raise authentication_error()
            timestamp, supplied = timestamps[0], signatures[0]
            if not webhook.TIMESTAMP_FORMAT.fullmatch(timestamp) or not webhook.SIGNATURE_FORMAT.fullmatch(supplied):
                raise authentication_error()
            try:
                max_age, future = webhook.timestamp_policy()
                key = webhook.load_key()
            except ValueError:
                raise HTTPException(503, "Webhook authentication is unavailable.") from None
            now = webhook.epoch_seconds()
            if not now - max_age <= int(timestamp) <= now + future:
                raise authentication_error()

            # Request.body() caches the original bytes for the downstream parser.
            if in_cloud():
                body = await request.body()
            else:
                request, body = await bounded_body(request)
            if not webhook.signature_matches(key, timestamp, body, supplied):
                raise authentication_error()
            return await handle(request)

        return verified
