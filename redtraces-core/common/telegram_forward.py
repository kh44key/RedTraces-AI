"""Keep only Telegram's explicit forwarding reference, never sender identity or inferred hops."""


def forward_evidence(message):
    header = getattr(message, "fwd_from", None)
    if not header:
        return {}
    origin = getattr(getattr(header, "from_id", None), "channel_id", None)
    post = getattr(header, "channel_post", None)
    visible = type(origin) is int and origin > 0
    return {
        "forward_origin": {
            "channel_id": str(origin) if visible else None,
            "message_id": post if visible and type(post) is int and post > 0 else None,
            "date": str(getattr(header, "date", "")) if visible else None,
            "status": "visible_metadata" if visible else "hidden_or_unavailable",
            "complete_chain_known": False,
        }
    }
