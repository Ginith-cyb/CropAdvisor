from threading import Lock

from starlette.responses import JSONResponse


DEFAULT_LIMITS = {
    "advice": 4,
    "report": 2,
    "weather": 3,
    "login": 3,
    "pdf": 2,
    "knowledge": 2
}


def work_category(method, path):

    parts = path.strip("/").split("/")

    if (
        method == "POST"
        and len(parts) == 3
        and parts[0] == "chats"
        and parts[2] == "messages"
    ):
        return "advice"

    if (
        method == "POST"
        and len(parts) == 2
        and parts[0] == "reports"
    ):
        return "report"

    if (
        method == "GET"
        and len(parts) == 3
        and parts[0] == "reports"
        and parts[2] == "pdf"
    ):
        return "pdf"

    if (
        (method == "POST" and path == "/weather")
        or (method == "GET" and path == "/locations/search")
    ):
        return "weather"

    if method == "POST" and path == "/auth/google":
        return "login"

    if method == "GET" and path == "/knowledge":
        return "knowledge"

    return None


class WorkCapacity:

    def __init__(self, max_total=8, limits=None):

        if type(max_total) is not int or max_total < 1:
            raise ValueError("Invalid total capacity")

        self.limits = dict(
            DEFAULT_LIMITS if limits is None else limits
        )

        if any(
            type(limit) is not int or limit < 1
            for limit in self.limits.values()
        ):
            raise ValueError("Invalid category capacity")

        self.max_total = max_total
        self.active = {}
        self.total = 0
        self.lock = Lock()

    def take(self, category):

        with self.lock:

            current = self.active.get(category, 0)

            if (
                self.total >= self.max_total
                or current >= self.limits[category]
            ):
                return False

            self.active[category] = current + 1
            self.total += 1

            return True

    def release(self, category):

        with self.lock:

            current = self.active.get(category, 0)

            if current < 1:
                raise RuntimeError("Capacity release without acquisition")

            if current == 1:
                self.active.pop(category)

            else:
                self.active[category] = current - 1

            self.total -= 1

    def snapshot(self):

        with self.lock:

            return {
                "active_total": self.total,
                "active_categories": dict(self.active)
            }


class WorkCapacityMiddleware:

    def __init__(self, app, limiter):

        self.app = app
        self.limiter = limiter

    async def __call__(self, scope, receive, send):

        if scope["type"] != "http":

            await self.app(scope, receive, send)
            return

        category = work_category(
            scope.get("method", ""),
            scope.get("path", "")
        )

        if category is None:

            await self.app(scope, receive, send)
            return

        if not self.limiter.take(category):

            response = JSONResponse(
                content={
                    "detail": "Service temporarily busy. Please try again."
                },
                status_code=503,
                headers={
                    "Retry-After": "2",
                    "Cache-Control": "no-store"
                }
            )

            await response(scope, receive, send)
            return

        try:

            await self.app(scope, receive, send)

        finally:

            self.limiter.release(category)
