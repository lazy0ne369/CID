"""Optional local-model reasoning layer (disabled by default)."""

from investigator.reasoning.adapter import run_local_model_reasoning
from investigator.reasoning.context import (
    DEFAULT_MAX_CONTEXT_CHARS,
    SYSTEM_PROMPT,
    build_reasoning_context,
)
from investigator.reasoning.endpoint import DEFAULT_OLLAMA_URL, validate_ollama_endpoint
from investigator.reasoning.models import (
    LocalModelReasonCode,
    LocalModelReasoningV1,
    LocalModelStatus,
    ModelHypothesisV1,
    ReasoningContextV1,
)
from investigator.reasoning.ollama_client import (
    DEFAULT_OLLAMA_TIMEOUT_SECONDS,
    MAX_OLLAMA_TIMEOUT_SECONDS,
    MIN_OLLAMA_TIMEOUT_SECONDS,
    OllamaChatClient,
)
from investigator.reasoning.validation import (
    DEFAULT_MAX_RESPONSE_BYTES,
    parse_and_validate_response,
)

__all__ = [
    "DEFAULT_MAX_CONTEXT_CHARS",
    "DEFAULT_MAX_RESPONSE_BYTES",
    "DEFAULT_OLLAMA_TIMEOUT_SECONDS",
    "DEFAULT_OLLAMA_URL",
    "LocalModelReasonCode",
    "LocalModelReasoningV1",
    "LocalModelStatus",
    "MAX_OLLAMA_TIMEOUT_SECONDS",
    "MIN_OLLAMA_TIMEOUT_SECONDS",
    "ModelHypothesisV1",
    "OllamaChatClient",
    "ReasoningContextV1",
    "SYSTEM_PROMPT",
    "build_reasoning_context",
    "parse_and_validate_response",
    "run_local_model_reasoning",
    "validate_ollama_endpoint",
]
