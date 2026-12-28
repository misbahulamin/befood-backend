"""Analytics domain errors (no Request/Response)."""


class AnalyticsError(Exception):
    code = 'ANALYTICS_ERROR'
    http_status = 400

    def __init__(self, message: str, *, errors: dict | None = None, code: str | None = None):
        super().__init__(message)
        self.errors = errors or {}
        if code:
            self.code = code


class AnalyticsValidationError(AnalyticsError):
    code = 'ANALYTICS_VALIDATION_ERROR'
    http_status = 422


class AnalyticsConflictError(AnalyticsError):
    code = 'ANALYTICS_CONFLICT'
    http_status = 409
