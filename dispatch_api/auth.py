"""
JWT 认证模块
提供 token_required 装饰器，用于保护 API 端点
"""
import jwt
import datetime
from functools import wraps
from flask import request, jsonify

from .config import JWT_SECRET, JWT_ALGORITHM, JWT_EXPIRY, API_USERS


def generate_token(username: str) -> str:
    """为指定用户生成 JWT Token"""
    payload = {
        'username': username,
        'iat': datetime.datetime.utcnow(),
        'exp': datetime.datetime.utcnow() + datetime.timedelta(seconds=JWT_EXPIRY),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def verify_password(username: str, password: str) -> bool:
    """验证 API 用户名密码"""
    return API_USERS.get(username) == password


def token_required(f):
    """Token 验证装饰器 — 与 HHD_API 项目模式一致"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({"code": 401, "message": "缺少认证令牌", "data": None}), 401
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            request.api_user = payload
        except jwt.ExpiredSignatureError:
            return jsonify({"code": 401, "message": "令牌已过期", "data": None}), 401
        except jwt.InvalidTokenError:
            return jsonify({"code": 401, "message": "无效令牌", "data": None}), 401
        return f(*args, **kwargs)
    return decorated
