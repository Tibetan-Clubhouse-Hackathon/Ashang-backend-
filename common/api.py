from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler


class AdultVerificationRequired(exceptions.PermissionDenied):
    default_detail = "Adult verification is required."
    default_code = "ADULT_VERIFICATION_REQUIRED"


class AccountUnavailable(exceptions.PermissionDenied):
    default_detail = "This account cannot use this feature."
    default_code = "ACCOUNT_UNAVAILABLE"


class TermsConsentRequired(exceptions.PermissionDenied):
    default_detail = "Accept the current service terms to continue."
    default_code = "TERMS_CONSENT_REQUIRED"


class ActionConflict(exceptions.APIException):
    status_code = 409
    default_detail = "The requested action conflicts with the current state."
    default_code = "STATE_CONFLICT"


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return response

    status_codes = {
        400: "INVALID_REQUEST",
        401: "UNAUTHENTICATED",
        403: "FORBIDDEN",
        404: "RESOURCE_NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "STATE_CONFLICT",
        429: "RATE_LIMITED",
        503: "SERVICE_UNAVAILABLE",
    }
    if isinstance(exc, exceptions.ValidationError):
        code = "INVALID_REQUEST"
        message = "The request is invalid."
    elif isinstance(exc, exceptions.NotAuthenticated):
        code = "UNAUTHENTICATED"
        message = "Authentication is required."
    elif response.status_code == 401:
        code = "UNAUTHENTICATED"
        message = str(getattr(exc, "detail", "Authentication is required."))
    elif isinstance(exc, exceptions.PermissionDenied):
        code = getattr(exc, "default_code", "FORBIDDEN").upper()
        message = str(getattr(exc, "detail", "Forbidden."))
    elif isinstance(exc, exceptions.APIException):
        code = getattr(exc, "default_code", "REQUEST_FAILED").upper()
        message = str(getattr(exc, "detail", "The request could not be completed."))
    else:
        code = status_codes.get(response.status_code, "REQUEST_FAILED")
        message = str(getattr(exc, "detail", "The request could not be completed."))

    request = context.get("request")
    response.data = {
        "code": code,
        "message": message,
        "requestId": getattr(request, "request_id", "req_unknown"),
    }
    return response
