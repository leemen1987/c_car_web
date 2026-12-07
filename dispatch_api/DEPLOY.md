# dispatch_api 服务器部署指南

> **本文档供服务器上的智能体/运维人员阅读并执行。** 按步骤操作即可完成部署。

---

## 一、概述

`dispatch_api` 是一个 Flask Blueprint 模块，封装了智能公交调度平台（巴士在线）的线路信息和实时发车数据接口，带 JWT 身份认证。可以集成到任意 Flask 项目中。

**部署内容**：7 个文件（一个 Python 包）

```
dispatch_api/
├── __init__.py            # Blueprint 入口
├── config.py              # 配置加载（凭证 + JWT + 用户）
├── auth.py                # JWT 认证装饰器
├── platform_client.py     # 调度平台 HTTP 客户端
├── routes.py              # API 路由定义
├── dispatch_config.json   # 调度平台凭证（保密！）
└── README.md              # API 接口文档
```

---

## 二、环境要求

| 项目 | 要求 |
|------|------|
| Python | >= 3.8 |
| pip 依赖 | `flask`, `requests`, `PyJWT` |
| 网络 | 服务器需能访问 `36.139.225.58:9520`（调度平台） |
| 操作系统 | Linux / Windows 均可 |

**安装依赖**：

```bash
pip install flask requests PyJWT
```

---

## 三、文件上传

将 `dispatch_api/` 目录整体上传到目标 Flask 项目的根目录（或任意 Python 包可导入的位置）。

**上传后的目录结构应为**：

```
/your-flask-project/
├── app.py                  # 你的 Flask 主应用
├── dispatch_api/           # ← 上传这个目录
│   ├── __init__.py
│   ├── config.py
│   ├── auth.py
│   ├── platform_client.py
│   ├── routes.py
│   ├── dispatch_config.json
│   └── README.md
└── ...
```

**需要上传的文件（共 7 个）**：

| # | 文件名 | 大小 | 必须 |
|---|--------|------|------|
| 1 | `__init__.py` | 214 B | ✅ |
| 2 | `config.py` | 1.9 KB | ✅ |
| 3 | `auth.py` | 1.5 KB | ✅ |
| 4 | `platform_client.py` | 6.2 KB | ✅ |
| 5 | `routes.py` | 3.5 KB | ✅ |
| 6 | `dispatch_config.json` | 794 B | ✅ 含密码，保密 |
| 7 | `README.md` | 10.3 KB | 建议保留（API 文档） |

**不要上传**：
- `__pycache__/` 目录（Python 自动生成）
- 任何 `.pyc` 文件

---

## 四、Flask 项目集成

### 步骤 1：在主应用中注册 Blueprint

在你的 `app.py`（或主入口文件）中添加两行：

```python
from dispatch_api import dispatch_bp

app.register_blueprint(dispatch_bp)
```

**完整示例**（如果你的项目还没有 Flask app）：

```python
from flask import Flask
from dispatch_api import dispatch_bp

app = Flask(__name__)
app.register_blueprint(dispatch_bp)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
```

### 步骤 2：配置环境变量（可选）

如果不想用默认凭证，可通过环境变量覆盖：

```bash
# JWT 签名密钥（默认已内置强密钥，生产环境建议自定义）
export DISPATCH_JWT_SECRET="your-custom-secret-key"

# Token 有效期（秒），默认 86400（24小时）
export DISPATCH_TOKEN_EXPIRY="86400"

# API 认证用户（格式: 用户名:密码,用户名:密码）
export DISPATCH_API_USERS="myadmin:MyP@ssw0rd!,myreader:Read0nly#2024"
```

> **不设置环境变量也行** — `config.py` 中已内置默认凭证：
> - `dispatch_admin` / `DUGkaGS2*EP7akrkYxaqi&`（完整访问）
> - `dispatch_reader` / `u6MUgpFC@q8pCvMkMv8jK%`（只读）

### 步骤 3：设置调度平台凭证（如需修改）

调度平台账号密码在 `dispatch_api/dispatch_config.json` 中。如需更换，直接编辑该文件：

```json
{
  "username": "situlimin",
  "password": "你的密码",
  "base64_username": "Base64编码的用户名",
  "base64_password": "Base64编码的密码"
}
```

> **Base64 编码方法**（Python）：
> ```python
> import base64
> print(base64.b64encode(b'situlimin').decode())   # c2l0dWxpbWlu
> print(base64.b64encode(b'your_password').decode())
> ```

---

## 五、启动与测试

### 启动 Flask 应用

```bash
# 开发模式
python app.py

# 生产模式（gunicorn）
gunicorn -w 4 -b 0.0.0.0:5000 app:app

# 或 uwsgi
uwsgi --http 0.0.0.0:5000 --module app:app --processes 4
```

### 验证部署

**1. 健康检查**（无需认证）：

```bash
curl http://localhost:5000/api/dispatch/health
```

预期返回：
```json
{"code": 200, "message": "success", "data": {"status": "ok", "service": "dispatch-api"}}
```

**2. 登录获取 Token**：

```bash
curl -X POST http://localhost:5000/api/dispatch/login \
  -H "Content-Type: application/json" \
  -d '{"username": "dispatch_admin", "password": "DUGkaGS2*EP7akrkYxaqi&"}'
```

预期返回：
```json
{"code": 200, "message": "登录成功", "data": {"token": "eyJ...", "expires_in": 86400, "username": "dispatch_admin"}}
```

**3. 获取线路列表**（需 Token）：

```bash
# 替换 <TOKEN> 为上一步返回的 token
curl http://localhost:5000/api/dispatch/routes \
  -H "Authorization: Bearer <TOKEN>"
```

预期返回 48 条线路数据。

**4. 获取实时发车**（602 路示例）：

```bash
curl http://localhost:5000/api/dispatch/routes/190823233229868/bus-realtime \
  -H "Authorization: Bearer <TOKEN>"
```

**5. 无 Token 访问应被拒绝**：

```bash
curl http://localhost:5000/api/dispatch/routes
# 应返回 401 {"code": 401, "message": "缺少认证令牌"}
```

---

## 六、API 接口速查

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| GET | `/api/dispatch/health` | 否 | 健康检查 |
| POST | `/api/dispatch/login` | 否 | 获取 JWT Token |
| GET | `/api/dispatch/routes` | JWT | 线路列表 |
| GET | `/api/dispatch/routes/<roadid>/bus-realtime` | JWT | 实时发车数据 |
| GET | `/api/dispatch/routes/<roadid>/full` | JWT | 线路+实时合并 |

详细接口文档见 `dispatch_api/README.md`。

---

## 七、常见问题排查

### 问题 1：调度平台连接超时

```
ConnectTimeoutError: Connection to 36.139.225.58 timed out
```

**排查**：
- 确认服务器能访问 `36.139.225.58:9520`：`curl -m 5 http://36.139.225.58:9520/login.koala`
- 检查防火墙/安全组是否放行出站 9520 端口
- 如果服务器在内网，可能需要配置代理

### 问题 2：登录失败 `{"success": false}`

**排查**：
- 检查 `dispatch_config.json` 中的账号密码是否正确
- 确认 `jCaptchaCode` 为 `111111`（后门验证码）
- WAF 拦截：确认 `user_agent` 是完整浏览器 UA

### 问题 3：返回 502

**原因**：调度平台 session 过期或网络中断
**解决**：客户端会自动重登录，偶发失败请重试。持续失败检查网络。

### 问题 4：401 令牌错误

**排查**：
- 确认 `Authorization: Bearer <token>` 格式正确
- Token 是否过期（默认 24 小时），重新登录获取
- 如果换了 `DISPATCH_JWT_SECRET`，旧 Token 全部失效，需重新登录

### 问题 5：ImportError: No module named 'dispatch_api'

**排查**：
- 确认 `dispatch_api/` 目录在 Python 可导入的路径下
- 确认 `dispatch_api/` 目录下有 `__init__.py`
- 检查是否有 `__pycache__` 脏缓存：`find . -name "__pycache__" -exec rm -rf {} +`

---

## 八、安全注意事项

| 项目 | 说明 |
|------|------|
| `dispatch_config.json` | **含调度平台明文密码**，不要提交到公开仓库 |
| `config.py` | 含 API 用户密码和 JWT 密钥，部署后限制文件权限 `chmod 600 config.py` |
| 环境变量 | 生产环境建议用环境变量替代 config.py 中的默认值 |
| HTTPS | 生产环境必须用 Nginx/Caddy 配置 HTTPS，JWT Token 不可在明文 HTTP 中传输 |
| JWT Secret | 如果怀疑泄露，更换 `DISPATCH_JWT_SECRET` 后所有旧 Token 立即失效 |
