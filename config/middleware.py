class FreshHtmlMiddleware:
    """Ask the browser to recheck HTML so it picks up the current design."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.get("Content-Type", "").startswith("text/html") or request.path == "/sw.js":
            response["Cache-Control"] = "no-store"
        return response
