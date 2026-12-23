"""
调度平台 API 配置模块
加载调度平台凭证和 JWT 配置
"""
import json
import os

# 配置文件路径（与本文件同目录）
_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dispatch_config.json')

# ---------- 调度平台配置 ----------
with open(_CONFIG_PATH, 'r', encoding='utf-8') as _f:
    _cfg = json.load(_f)

PLATFORM_BASE_URL = os.environ.get('DISPATCH_PLATFORM_BASE_URL') or _cfg['base_url']
# 当走临时转发器时（base_url 指向本地 relay），需保留原 Host 头
PLATFORM_FORWARD_HOST = os.environ.get('DISPATCH_PLATFORM_HOST', '')
PLATFORM_USERNAME = _cfg['username']
PLATFORM_PASSWORD = _cfg['password']
PLATFORM_BASE64_USER = _cfg['base64_username']
PLATFORM_BASE64_PASS = _cfg['base64_password']
PLATFORM_CAPTCHA_BYPASS = _cfg.get('captcha_bypass', '111111')
PLATFORM_LOGIN_URL = _cfg.get('login_url', '/login.koala')
PLATFORM_USER_AGENT = _cfg.get(
    'user_agent',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
)
PLATFORM_ROAD_LIST_URL = _cfg.get('apis', {}).get('road_list', '/BsRoadinfo/pageJson.koala?page=0&pagesize=50')
PLATFORM_BUS_REALTIME_URL = _cfg.get('apis', {}).get(
    'bus_realtime', '/BsBusinfo/busRealTimeStateinfoJson.koala?roadid={roadid}&nocache={timestamp}'
)

# ---------- JWT 配置 ----------
JWT_SECRET = os.environ.get('DISPATCH_JWT_SECRET', '337346d604664dc1754c8957db4e31df09dd384b54f35f085f25ad10451728b6')
JWT_ALGORITHM = 'HS256'
JWT_EXPIRY = int(os.environ.get('DISPATCH_TOKEN_EXPIRY', '86400'))

# ---------- API 认证用户 ----------
# 可通过环境变量 DISPATCH_API_USERS 覆盖，格式: "user1:pass1,user2:pass2"
_default_users = {
    'dispatch_admin': 'DUGkaGS2*EP7akrkYxaqi&',
    'dispatch_reader': 'u6MUgpFC@q8pCvMkMv8jK%',
}
_env_users = os.environ.get('DISPATCH_API_USERS', '')
if _env_users:
    _default_users = {}
    for _pair in _env_users.split(','):
        if ':' in _pair:
            _u, _p = _pair.split(':', 1)
            _default_users[_u.strip()] = _p.strip()

API_USERS = _default_users
