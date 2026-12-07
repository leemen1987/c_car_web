"""
调度平台 API Blueprint
在任意 Flask 项目中一行集成:
    from dispatch_api import dispatch_bp
    app.register_blueprint(dispatch_bp)
"""
from .routes import dispatch_bp

__all__ = ['dispatch_bp']
