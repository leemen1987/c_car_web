"""
调度API 调用日志记录
"""
import time
from datetime import datetime
from flask import request
from models import db


class ApiLog(db.Model):
    """API 调用日志"""
    __tablename__ = 'api_logs'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    endpoint = db.Column(db.String(200), default='')
    method = db.Column(db.String(10), default='')
    status_code = db.Column(db.Integer, default=0)
    duration_ms = db.Column(db.Integer, default=0)
    client_ip = db.Column(db.String(50), default='')
    user_agent = db.Column(db.String(255), default='')
    created_at = db.Column(db.DateTime, default=datetime.now)

    def to_dict(self):
        return {
            'id': self.id,
            'endpoint': self.endpoint,
            'method': self.method,
            'status_code': self.status_code,
            'duration_ms': self.duration_ms,
            'client_ip': self.client_ip,
            'user_agent': self.user_agent[:100] if self.user_agent else '',
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S') if self.created_at else None
        }


def init_api_logging(app):
    """注册 API 调用记录中间件（仅记录 /api/dispatch/ 路径）"""

    @app.before_request
    def _log_start():
        if request.path.startswith('/api/dispatch/'):
            request._api_start_time = time.time()

    @app.after_request
    def _log_end(response):
        if hasattr(request, '_api_start_time') and request.path.startswith('/api/dispatch/'):
            duration = int((time.time() - request._api_start_time) * 1000)
            try:
                log = ApiLog(
                    endpoint=request.path,
                    method=request.method,
                    status_code=response.status_code,
                    duration_ms=duration,
                    client_ip=request.remote_addr or '',
                    user_agent=request.headers.get('User-Agent', '')[:255]
                )
                db.session.add(log)
                # 每次写入时顺带清理7天前的日志
                from datetime import datetime, timedelta
                cutoff = datetime.now() - timedelta(days=7)
                ApiLog.query.filter(ApiLog.created_at < cutoff).delete()
                db.session.commit()
            except Exception:
                db.session.rollback()
        return response
