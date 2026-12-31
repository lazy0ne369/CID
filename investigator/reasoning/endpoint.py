"""Strict loopback-only URL validation for optional local Ollama endpoints."""

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from investigator.reasoning.models import LocalModelReasonCode, LocalModelStatus

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
_ALLOWED_SCHEMES = frozenset({"http", "https"})
_ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

ResolverFn = Callable[[str, int], list[tuple[object, ...]]]


@dataclass(frozen=True, slots=True)
class EndpointValidationResult:
    ok: bool
    canonical_url: str | None = None
    status: LocalModelStatus | None = None
    reason_code: LocalModelReasonCode | None = None


def _default_resolver(host: str, port: int) -> list[tuple[object, ...]]:
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


def _reject(
    status: LocalModelStatus, reason_code: LocalModelReasonCode
) -> EndpointValidationResult:
    return EndpointValidationResult(
        ok=False,
        canonical_url=None,
        status=status,
        reason_code=reason_code,
    )


def validate_ollama_endpoint(
    raw_url: str,
    *,
    resolver: ResolverFn | None = None,
) -> EndpointValidationResult:
    """Validate that an Ollama base URL is strictly loopback and credential-free."""
    if not raw_url or not isinstance(raw_url, str):
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.INVALID_URL
        )
    cleaned = raw_url.strip()
    if not cleaned or any(ord(ch) < 32 or ch.isspace() for ch in cleaned):
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.INVALID_URL
        )

    try:
        parsed = urlsplit(cleaned)
    except ValueError:
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.INVALID_URL
        )

    scheme = parsed.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.UNSUPPORTED_SCHEME
        )

    if parsed.username is not None or parsed.password is not None:
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT,
            LocalModelReasonCode.EMBEDDED_CREDENTIALS,
        )

    if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT,
            LocalModelReasonCode.UNEXPECTED_URL_COMPONENT,
        )

    try:
        port = parsed.port
    except ValueError:
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.INVALID_URL
        )
    if port is not None and not 1 <= port <= 65535:
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.INVALID_URL
        )

    raw_host = parsed.hostname
    if not raw_host:
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.INVALID_URL
        )
    host = raw_host.lower()
    if host not in _ALLOWED_HOSTS:
        return _reject(
            LocalModelStatus.REJECTED_ENDPOINT, LocalModelReasonCode.NON_LOOPBACK_HOST
        )

    if host == "localhost":
        resolve = resolver if resolver is not None else _default_resolver
        lookup_port = port if port is not None else (443 if scheme == "https" else 80)
        try:
            infos = resolve(host, lookup_port)
        except socket.gaierror:
            return _reject(LocalModelStatus.UNAVAILABLE, LocalModelReasonCode.DNS_ERROR)
        if not infos:
            return _reject(LocalModelStatus.UNAVAILABLE, LocalModelReasonCode.DNS_ERROR)
        for info in infos:
            sockaddr = info[4]
            if not isinstance(sockaddr, tuple) or not sockaddr:
                return _reject(
                    LocalModelStatus.REJECTED_ENDPOINT,
                    LocalModelReasonCode.NON_LOOPBACK_HOST,
                )
            ip_text = str(sockaddr[0]).split("%", 1)[0]
            try:
                addr = ipaddress.ip_address(ip_text)
            except ValueError:
                return _reject(
                    LocalModelStatus.REJECTED_ENDPOINT,
                    LocalModelReasonCode.NON_LOOPBACK_HOST,
                )
            if not addr.is_loopback:
                return _reject(
                    LocalModelStatus.REJECTED_ENDPOINT,
                    LocalModelReasonCode.NON_LOOPBACK_HOST,
                )

    formatted_host = f"[{host}]" if ":" in host else host
    canonical = (
        f"{scheme}://{formatted_host}:{port}"
        if port is not None
        else f"{scheme}://{formatted_host}"
    )
    return EndpointValidationResult(ok=True, canonical_url=canonical)
