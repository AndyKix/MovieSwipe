from django.conf import settings

from .services.telegram import enabled

BASE_POLICY = (
    "default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; "
    "base-uri 'none'; form-action 'self'; object-src 'none'; "
)
BROWSER_POLICY = BASE_POLICY + "script-src 'self'; frame-ancestors 'none'"
TELEGRAM_POLICY = (
    BASE_POLICY + "script-src 'self' https://telegram.org/js/telegram-web-app.js; "
    "frame-ancestors https://web.telegram.org https://webk.telegram.org https://webz.telegram.org"
)


def mini_app_headers(get_response):
    def middleware(request):
        response = get_response(request)
        match = request.resolver_match
        if not match or match.namespace == "admin" or match.url_name == "artwork":
            response.setdefault("Content-Security-Policy", BROWSER_POLICY)
            return response
        launch = match.url_name == "telegram"
        if enabled() and (launch or request.session.get("telegram_user")):
            response["Content-Security-Policy"] = TELEGRAM_POLICY
            # Only the listed Telegram Web origins may frame these pages.
            del response["X-Frame-Options"]
            if request.is_secure() and request.headers.get("Sec-Fetch-Dest") == "iframe":
                for name in (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME):
                    if name in response.cookies:
                        response.cookies[name]["samesite"] = "None"
                        response.cookies[name]["secure"] = True
        else:
            response["Content-Security-Policy"] = BROWSER_POLICY
        return response

    return middleware


def record_traffic(get_response):
    from django.db import OperationalError

    from .services.metrics import record_page

    pages = {"home", "about", "catalog", "taste", "list", "create", "setup", "room"}

    def middleware(request):
        response = get_response(request)
        match = request.resolver_match
        if (
            request.method == "GET"
            and response.status_code == 200
            and match
            and not match.namespace
            and match.url_name in pages
            and response.get("Content-Type", "").startswith("text/html")
            and request.headers.get("Sec-Purpose") != "prefetch"
        ):
            try:
                record_page(request.session)
            except OperationalError:
                # A busy analytics table must not interrupt a vote.
                pass
        return response

    return middleware
