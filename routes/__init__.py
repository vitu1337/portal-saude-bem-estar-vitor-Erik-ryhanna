from routes.admin_routes import admin_bp
from routes.auth_routes import auth_bp
from routes.public_routes import public_bp
from routes.user_routes import user_bp


def registrar_blueprints(app):
    for bp in (public_bp, auth_bp, user_bp, admin_bp):
        app.register_blueprint(bp)
