from rest_framework.pagination import CursorPagination
from rest_framework.response import Response


class ApiCursorPagination(CursorPagination):
    page_size = 20
    page_size_query_param = "pageSize"
    max_page_size = 50
    ordering = "-created_at"

    def get_paginated_response(self, data):
        next_cursor = None
        if self.get_next_link():
            from urllib.parse import parse_qs, urlparse

            next_cursor = parse_qs(urlparse(self.get_next_link()).query).get("cursor", [None])[0]
        return Response({"results": data, "nextCursor": next_cursor})
