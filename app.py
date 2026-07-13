from __future__ import annotations

import os
from flask import Flask, redirect, render_template, request, url_for

from scraper import crawl_site
from storage import get_places, init_db


def create_app() -> Flask:
    app = Flask(__name__)
    init_db()

    @app.get("/")
    def index():
        rating_filter = request.args.get("rating", type=int)
        places = get_places(rating_filter=rating_filter)
        return render_template("index.html", places=places, rating_filter=rating_filter)

    @app.post("/crawl")
    def crawl():
        crawl_site()
        return redirect(url_for("index"))

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
