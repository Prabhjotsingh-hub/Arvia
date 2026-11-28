import logging

from apps.core.context import get_context


class RequestIDFilter(logging.Filter):
    def filter(self, record):
        record.request_id = get_context().get("request_id", "-")
        return True
