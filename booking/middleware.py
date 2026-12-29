"""Test login stub.

The real product reads the signed-in employee from SSO (out of scope for this
task).  The local package exposes the employee through request headers so the
verifier can act as different bookers without any authentication database
lookup.  This middleware deliberately performs no SQL query.
"""


class CurrentEmployeeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.employee_no = request.headers.get("X-Employee-No", "E001")
        raw_id = request.headers.get("X-Employee-Id", "1")
        try:
            request.employee_id = int(raw_id)
        except (TypeError, ValueError):
            request.employee_id = 1
        return self.get_response(request)
