# 智能公交调度 API 使用说明

> 基于 JWT 认证的 REST API，提供线路信息和实时发车数据。

## 快速开始

### 1. 获取 Token

```bash
curl -X POST https://www.dzcz.top/api/dispatch/login \
  -H "Content-Type: application/json" \
  -d '{"username": "你的用户名", "password": "你的密码"}'
```

返回：
```json
{
  "code": 200,
  "data": {
    "token": "eyJhbGciOiJIUzI1NiIs...",
    "expires_in": 86400,
    "username": "dispatch_admin"
  }
}
```

### 2. 调用接口

所有需要认证的接口在请求头加 `Authorization: Bearer <token>`。

---

## 接口列表

### GET /api/dispatch/health
健康检查，无需认证。

```bash
curl https://www.dzcz.top/api/dispatch/health
```

### POST /api/dispatch/login
登录获取 Token。

| 参数 | 类型 | 说明 |
|------|------|------|
| username | string | 用户名 |
| password | string | 密码 |

### GET /api/dispatch/routes
获取线路列表（需 Token）。

| 参数 | 类型 | 说明 |
|------|------|------|
| page | int | 页码，默认 0 |
| pagesize | int | 每页数量，默认 50 |

### GET /api/dispatch/routes/{roadid}/bus-realtime
获取指定线路实时发车数据（需 Token）。

| 参数 | 类型 | 说明 |
|------|------|------|
| roadid | string | 线路 ID |

### GET /api/dispatch/routes/{roadid}/full
获取线路详情 + 实时发车合并数据（需 Token）。

---

## 错误码

| 码 | 说明 |
|----|------|
| 200 | 成功 |
| 400 | 参数错误 |
| 401 | 认证失败（缺少或过期 Token） |
| 502 | 调度平台数据获取失败 |

## Token 有效期
默认 24 小时（86400 秒），过期后需重新登录。

## 联系方式
如需 API 账号，请联系系统管理员。
