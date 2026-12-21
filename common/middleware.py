import logging
import uuid

from django.http import JsonResponse


logger = logging.getLogger(__name__)


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = f"req_{uuid.uuid4().hex}"
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        return response

    def process_exception(self, request, exception):
        logger.error(
            "Unhandled request error",
            extra={
                "request_id": request.request_id,
                "error_type": type(exception).__name__,
            },
        )
        response = JsonResponse({
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred.",
            "requestId": request.request_id,
        }, status=500)
        response["X-Request-ID"] = request.request_id
        return response
