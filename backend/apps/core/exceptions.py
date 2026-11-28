from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler as drf_exception_handler

from apps.core.context import get_context


class DomainError(APIException):
    status_code = 422
    default_code = "domain_error"
    default_detail = "The request could not be processed."


class InsufficientDataError(DomainError):
    default_code = "insufficient_data"
    default_detail = "Not enough data is available to complete this operation."


class ProviderUnavailableError(DomainError):
    status_code = 503
    default_code = "provider_unavailable"
    default_detail = "All upstream data providers failed."


class NonAdvisoryViolation(DomainError):
    status_code = 500
    default_code = "non_advisory_violation"
    default_detail = "Generated content violated the non-advisory output policy."


def exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "error_dict") else exc.messages
        exc = ValidationError(detail=detail)
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    response.data = {
        "error": {
            "code": getattr(exc, "default_code", "error"),
            "status": response.status_code,
            "detail": response.data,
            "request_id": get_context().get("request_id"),
        }
    }
    return response
