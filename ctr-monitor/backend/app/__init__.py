import logging
from urllib.parse import urlsplit

from flask import Flask, request, send_from_directory

from . import config


def create_app(start_dispatcher=True):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024
    app.json.ensure_ascii = False

    @app.before_request
    def guard():
        """The app has no login, so it must not answer other sites: unknown Host headers (DNS rebinding) are
        refused, and so are state-changing requests that a browser sends from another origin (CSRF)."""
        if not config.host_allowed(config.hostname_of(request.host)):
            return {"error": f"host {request.host!r} is not allowed — open the app as http://localhost:<port>, "
                             "or list this host name in CTR_ALLOWED_HOSTS"}, 403
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("Origin")
            if origin is not None:
                netloc = urlsplit(origin).netloc.lower()
                if netloc != request.host.lower() and not config.host_allowed(config.hostname_of(netloc)):
                    return {"error": "cross-site request refused"}, 403
            elif request.headers.get("Sec-Fetch-Site", "same-origin") == "cross-site":
                return {"error": "cross-site request refused"}, 403
        return None

    from .api import bp
    app.register_blueprint(bp)

    # single-page app: real files from the React build, everything else → index.html
    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def spa(path):
        if path.startswith("api/"):
            return {"error": "not found"}, 404
        if path and (config.STATIC_DIR / path).is_file():
            return send_from_directory(config.STATIC_DIR, path, max_age=31536000 if path.startswith("assets/") else 0)
        if (config.STATIC_DIR / "index.html").is_file():
            return send_from_directory(config.STATIC_DIR, "index.html", max_age=0)
        return ("frontend not built — run `npm run build` in frontend/ or use the Vite dev server", 404)

    if start_dispatcher:
        from .jobs import dispatcher
        dispatcher.start()
    return app
