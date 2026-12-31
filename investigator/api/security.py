"""Local-only security helpers for the optional FastAPI interface."""

ALLOWED_DEV_ORIGINS = frozenset(
    {
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    }
)
ALLOWED_BIND_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CLIENT_HEADER_NAME = "X-CID-Client"
CLIENT_HEADER_VALUE = "local-ui"


def validate_bind_host(host: str) -> str:
    """Restrict the local API server strictly to loopback addresses."""
    normalized = host.strip().lower()
    if normalized not in ALLOWED_BIND_HOSTS:
        raise ValueError(f"API server must bind to a loopback host, got {host!r}")
    return normalized


def is_allowed_origin(origin: str, *, host_header: str | None = None) -> bool:
    """Allow only local Vite dev origins or exact same-origin requests."""
    cleaned = origin.strip().rstrip("/")
    if cleaned in ALLOWED_DEV_ORIGINS:
        return True
    if host_header:
        host = host_header.strip()
        if cleaned in (f"http://{host}", f"https://{host}"):
            return True
    return False


def error_body(code: str, field: str | None, message: str) -> dict[str, str | None]:
    """Return the canonical API error envelope matching Phase 2 validation errors."""
    return {"code": code, "field": field, "message": message}
