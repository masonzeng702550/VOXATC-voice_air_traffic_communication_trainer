import os
from flask import Flask
from flask_cors import CORS


def create_app():
    app = Flask(__name__)
    CORS(app)

    app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50MB

    app.config["ATIS_URLS"] = {
        "RCSS": "https://stream.twatc.net/RCSS_ATIS",
    }

    app.config["TEMP_DIR"] = "/tmp"
    os.makedirs(app.config["TEMP_DIR"], exist_ok=True)

    from app.routes import bp
    app.register_blueprint(bp)

    return app
