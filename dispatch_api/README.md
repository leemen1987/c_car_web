# 调度平台 API 模块 (dispatch_api)

> 封装智能公交综合信息管理系统（巴士在线）的线路信息和实时发车数据接口，带 JWT 身份认证的 Flask Blueprint，可在任意 Python Flask 项目中一键集成。

---

## 目录

- [快速集成](#快速集成)
- [环境变量配置](#环境变量配置)
- [API 接口文档](#api-接口文档)
- [数据字段说明](#数据字段说明)
- [完整调用示例](#完整调用示例)
- [常见问题](#常见问题)

---

## 快速集成

### 1. 安装依赖

```bash
pip install flask requests PyJWT
```

### 2. 复制 `dispatch_api/` 目录到你的项目根目录

### 3. 在 Flask 应用中注册 Blueprint

```python
from flask import Flask
from dispatch_api import dispatch_bp

app = Flask(__name__)
app.register_blueprint(dispatch_bp)
```

### 4. 设置环境变量

```bash
# JWT 密钥（必须修改为自定义值）
export DISPATCH_JWT_SECRET="your-secret-key-here"

# Token 有效期（秒），默认 86400（24小时）
export DISPATCH_TOKEN_EXPIRY="86400"

# API 认证用户（格式: 用户名:密码,用户名:密码）
export DISPATCH_API_USERS="admin:your_password,api_reader:reader_pass"
```

### 5. 启动测试

```bash
curl http://localhost:5000/api/dispatch/health
# 返回: {"code": 200, "message": "success", "data": {"status": "ok", "service": "dispatch-api"}}
```

---

## 环境变量配置

| 环境变量 | 必填 | 默认值 | 说明 |
|----------|------|--------|------|
| `DISPATCH_JWT_SECRET` | 是 | `dispatch-api-default-secret-change-me` | JWT 签名密钥，生产环境必须修改 |
| `DISPATCH_TOKEN_EXPIRY` | 否 | `86400` | Token 有效期（秒） |
| `DISPATCH_API_USERS` | 否 | `admin:admin123` | API 认证用户列表，逗号分隔 |

> **安全提醒**：调度平台的账号密码在 `dispatch_api/dispatch_config.json` 中，该文件**不要提交到公开仓库**。API 认证用户通过环境变量配置，不写入代码。

---

## API 接口文档

**Base URL**: `http://<your-host>/api/dispatch`

**认证方式**: 除 `/login` 和 `/health` 外，所有接口需在请求头携带 JWT Token：
```
Authorization: Bearer <token>
```

---

### 1. API 登录

获取访问 Token。

```
POST /api/dispatch/login
```

**请求体**：
```json
{
    "username": "admin",
    "password": "admin123"
}
```

**成功响应**：
```json
{
    "code": 200,
    "message": "登录成功",
    "data": {
        "token": "eyJhbGciOiJIUzI1NiIs...",
        "expires_in": 86400,
        "username": "admin"
    }
}
```

**失败响应**：
```json
{
    "code": 401,
    "message": "用户名或密码错误",
    "data": null
}
```

---

### 2. 获取线路列表

```
GET /api/dispatch/routes?page=0&pagesize=50
Authorization: Bearer <token>
```

**查询参数**：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `page` | int | 0 | 页码（从 0 开始） |
| `pagesize` | int | 50 | 每页条数 |

**成功响应**：
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "routes": [
            {
                "roadid": "190823233229868",
                "roadname": "602",
                "firstsite": "义祠站",
                "lastsite": "开平南站",
                "upfirsttime": "06:30",
                "uplasttime": "21:00",
                "downfirsttime": "06:30",
                "downlasttime": "21:09",
                "dispatchmode": "人工计划",
                "roadcode": "000071",
                "autooperation": "营运线路"
            }
        ],
        "count": 48,
        "page": 0,
        "pagesize": 50
    }
}
```

---

### 3. 获取实时发车数据

```
GET /api/dispatch/routes/<roadid>/bus-realtime
Authorization: Bearer <token>
```

**路径参数**：

| 参数 | 类型 | 说明 |
|------|------|------|
| `roadid` | string | 线路 ID（从线路列表获取） |

**成功响应**：
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "roadid": "190823233229868",
        "buses": [
            {
                "busplate": "粤J03883D",
                "drivername": "黄松锋",
                "plantime": "11:15",
                "stationno": "31",
                "gpsValue": "22.326115981,112.683368626,2",
                "busspeed": "32.0",
                "roadstatus": "3",
                "workstatus": "2",
                "dispatchstatus": "0",
                "internalno": "18269",
                "sitestate": "1",
                "plantocurrent": "0/5"
            }
        ],
        "count": 7
    }
}
```

---

### 4. 获取线路详情 + 实时发车（合并）

```
GET /api/dispatch/routes/<roadid>/full
Authorization: Bearer <token>
```

**成功响应**：
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "route": {
            "roadid": "190823233229868",
            "roadname": "602",
            "firstsite": "义祠站",
            "lastsite": "开平南站",
            ...
        },
        "buses": [...],
        "bus_count": 7
    }
}
```

---

### 5. 健康检查

```
GET /api/dispatch/health
```

**响应**：
```json
{
    "code": 200,
    "message": "success",
    "data": {
        "status": "ok",
        "service": "dispatch-api"
    }
}
```

---

## 数据字段说明

### 线路字段（routes）

| 字段 | 说明 | 示例 |
|------|------|------|
| `roadid` | 线路唯一 ID | `190823233229868` |
| `roadname` | 线路名称 | `602` |
| `firstsite` | 起点站 | `义祠站` |
| `lastsite` | 终点站 | `开平南站` |
| `upfirsttime` | 上行首班时间 | `06:30` |
| `uplasttime` | 上行末班时间 | `21:00` |
| `downfirsttime` | 下行首班时间 | `06:30` |
| `downlasttime` | 下行末班时间 | `21:09` |
| `dispatchmode` | 发车模式 | `人工计划` / `自动计划` |
| `roadcode` | 线路编码 | `000071` |
| `autooperation` | 运营类型 | `营运线路` / `非营运线路` |
| `roadtype` | 线路类型 | `0` / `1` |

### 实时发车字段（buses）

| 字段 | 说明 | 示例 |
|------|------|------|
| `busplate` | 车牌号 | `粤J03883D` |
| `drivername` | 驾驶员姓名 | `黄松锋` |
| `plantime` | 计划发车时间 | `11:15` |
| `stationno` | 当前站点序号 | `31` |
| `gpsValue` | GPS 坐标 (纬度,经度,方向) | `22.326,112.683,2` |
| `busspeed` | 车速 (km/h) | `32.0` |
| `roadstatus` | 运行状态 (0-4) | `3` |
| `workstatus` | 工作状态 | `1` / `2` |
| `dispatchstatus` | 调度状态 | `0` / `2` |
| `internalno` | 内部编号 | `18269` |
| `sitestate` | 站点状态 | `0` / `1` |
| `plantocurrent` | 计划/当前行程 | `0/5` |

---

## 完整调用示例

### Python requests 调用

```python
import requests

BASE = 'http://localhost:5000/api/dispatch'

# 1. 登录获取 token
resp = requests.post(f'{BASE}/login', json={
    'username': 'admin',
    'password': 'admin123'
})
token = resp.json()['data']['token']
headers = {'Authorization': f'Bearer {token}'}

# 2. 获取线路列表
resp = requests.get(f'{BASE}/routes', headers=headers)
routes = resp.json()['data']['routes']
print(f"共 {len(routes)} 条线路")

# 3. 获取 602 路实时发车
resp = requests.get(f'{BASE}/routes/190823233229868/bus-realtime', headers=headers)
buses = resp.json()['data']['buses']
for b in buses:
    print(f"{b['busplate']} | {b['drivername']} | 计划 {b['plantime']} | 速度 {b['busspeed']}")

# 4. 一次获取线路+实时
resp = requests.get(f'{BASE}/routes/190823233229868/full', headers=headers)
data = resp.json()['data']
print(f"线路: {data['route']['roadname']} ({data['route']['firstsite']} → {data['route']['lastsite']})")
print(f"在运行: {data['bus_count']} 辆")
```

### curl 调用

```bash
# 登录
TOKEN=$(curl -s -X POST http://localhost:5000/api/dispatch/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}' | python -c "import sys,json; print(json.load(sys.stdin)['data']['token'])")

# 获取线路
curl -s http://localhost:5000/api/dispatch/routes \
  -H "Authorization: Bearer $TOKEN"

# 获取实时发车
curl -s http://localhost:5000/api/dispatch/routes/190823233229868/bus-realtime \
  -H "Authorization: Bearer $TOKEN"
```

### JavaScript (前端) 调用

```javascript
// 登录
const loginResp = await fetch('/api/dispatch/login', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({username: 'admin', password: 'admin123'})
});
const {data: {token}} = await loginResp.json();

// 获取实时发车
const resp = await fetch('/api/dispatch/routes/190823233229868/bus-realtime', {
    headers: {'Authorization': `Bearer ${token}`}
});
const {data} = await resp.json();
console.log(`在运行: ${data.count} 辆`);
```

---

## 常见问题

### Q: 调度平台登录失败怎么办？
**A:** 检查以下几项：
1. `dispatch_config.json` 中的账号密码是否正确
2. 网络是否能访问 `36.139.225.58:9520`
3. WAF（雷池）是否拦截 — 确认 `user_agent` 字段是浏览器 UA

### Q: 返回 502 错误？
**A:** 调度平台数据获取失败，通常是：
1. 调度平台 session 过期（客户端会自动重登录，偶发失败请重试）
2. 网络不通或调度平台宕机
3. `roadid` 不存在

### Q: 如何添加更多 API 用户？
**A:** 设置环境变量 `DISPATCH_API_USERS`：
```bash
export DISPATCH_API_USERS="user1:pass1,user2:pass2,user3:pass3"
```

### Q: 分页为什么从 0 开始？
**A:** 调度平台 API 的分页参数 `page` 从 0 开始计数，且参数名是 `pagesize` 不是 `rows`。

### Q: 如何在已有项目中使用而不冲突？
**A:** `dispatch_bp` 使用 `/api/dispatch` 前缀，不会与其他路由冲突。如果需要修改前缀，编辑 `dispatch_api/routes.py` 中的 `url_prefix`。

---

## 文件结构

```
dispatch_api/
├── __init__.py            # Blueprint 入口，导出 dispatch_bp
├── config.py              # 配置加载（凭证 + JWT + 用户）
├── platform_client.py     # 调度平台 HTTP 客户端（登录/会话/数据获取）
├── routes.py              # API 路由定义
├── auth.py                # JWT 认证装饰器
├── dispatch_config.json   # 调度平台凭证（保密）
└── README.md              # 本文档
```
