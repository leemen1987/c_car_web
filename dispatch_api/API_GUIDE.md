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

**请求方法：GET**（除登录外，所有接口都用 GET）

**请求头**：
```
Authorization: Bearer 你的token
```

> ⚠️ `Bearer` 和 token 之间有**一个空格**，token **不带尖括号**。
> 正确：`Bearer eyJhbGciOiJI...`
> 错误：`Bearer <eyJhbGciOiJI...>` ← 尖括号去掉

**Postman 设置**：
1. 方法选 **GET**
2. Header 加 `Authorization` = `Bearer 你的token`
3. 点 Send

---

## 接口列表

### GET /api/dispatch/health
健康检查，无需认证。

```bash
curl https://www.dzcz.top/api/dispatch/health
```

### POST /api/dispatch/login
登录获取 Token。参数支持 **JSON body** 或 **Query 参数** 两种方式。

**方式一：JSON body**（推荐）
```bash
curl -X POST https://www.dzcz.top:8008/api/dispatch/login \
  -H "Content-Type: application/json" \
  -d '{"username": "dispatch_admin", "password": "你的密码"}'
```

**方式二：Query 参数**
```bash
curl -X POST "https://www.dzcz.top:8008/api/dispatch/login?username=dispatch_admin&password=你的密码"
```

| 参数 | 类型 | 说明 |
|------|------|------|
| username | string | 用户名 |
| password | string | 密码 |

**Postman 测试**：选 `Body → raw → JSON`，内容 `{"username": "xxx", "password": "xxx"}`

---

## JWT 密钥直连（高级）

如果已知 JWT 密钥（`DISPATCH_JWT_SECRET`），可自行生成 Token 跳过登录：

```python
import jwt, time
token = jwt.encode({
    "sub": "your_username",
    "iat": int(time.time()),
    "exp": int(time.time()) + 86400
}, "你的JWT密钥", algorithm="HS256")
```

然后直接调用：`Authorization: Bearer <token>`

> ⚠️ **安全提示**：JWT 密钥泄露 = 所有接口免密访问，请妥善保管。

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

### GET /api/dispatch/routes/{roadid}/stations
获取指定线路的站点列表（需 Token）。

| 参数 | 类型 | 说明 |
|------|------|------|
| direction | string | `up`=上行，`down`=下行，缺省=双向 |

返回字段：`siteName`（站名）、`siteOrder`（顺序）、`sitedirection`（方向）、`sitemileage` 等。

### GET /api/dispatch/routes/{roadid}/full
获取线路详情 + 实时发车 + 站点数据（需 Token）。

返回：`route`（线路）、`buses`（实时车辆）、`stations`（站点列表）。

---

## 数据字段说明

### 线路字段
| 字段 | 说明 |
|------|------|
| roadid | 线路ID |
| roadname | 线路名称 |
| firstsite / lastsite | 起终点站 |
| upfirsttime / uplasttime | 上行首末班 |
| downfirsttime / downlasttime | 下行首末班 |

### 站点字段
| 字段 | 说明 |
|------|------|
| siteName | 站名 |
| siteOrder | 站点序号 |
| sitedirection | 方向（上行/下行） |
| sitemileage | 里程 |
| roadid | 所属线路ID |

### 实时车辆字段
| 字段 | 说明 |
|------|------|
| busplate | 车牌号 |
| drivername | 司机名 |
| plantime | 计划发车时间 |
| busspeed | 速度(km/h) |
| stationno | 当前站号 |
| gpsValue | GPS坐标 |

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
