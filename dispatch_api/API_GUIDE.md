# 智能公交调度 API 使用说明

> 基于 JWT 认证的 REST API，提供线路、站点、实时发车、线路轨迹数据。

**基础地址**：`http://www.dzcz.top:8008/api/dispatch`

---

## 双 API 架构

| API | 地址 | 职责 |
|-----|------|------|
| **本 API** | `dzcz.top:8008/api/dispatch` | 线路、站点、轨迹、发车计划 |
| **58088（供应商）** | `36.139.225.58:58088/app` | 车辆实时 GPS + 行驶方向 |

> 车辆实时位置请直接查询 58088，本 API 不代理。两个 API 各取所需，互不依赖。

### 58088 API 使用

**1. 登录**
```bash
curl -X POST http://36.139.225.58:58088/app/login \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "userName=transmitDev&passWord=你的密码"
```
返回 `JSESSIONID`，后续请求 Cookie 带上。

**2. 车辆实时信息**
```bash
curl -X POST http://36.139.225.58:58088/app/getAppStatusInfoData \
  -H "Content-Type: application/json" \
  -H "Cookie: JSESSIONID=你的会话ID" \
  -d '{"RoadID": "线路ID"}'
```

**关键字段**：
| 字段 | 说明 |
|------|------|
| **RoadType** | **行驶方向**（0=上行, 1=下行, 2=左总站, 3=右总站, 4=其他） |
| BusPlate | 车牌号 |
| GpsCode | 纬度经度（WGS84，度分格式） |
| GpsDirection | 方位角（度） |
| GpsSpeed | 速度（km/h） |
| SiteName / SiteNo | 当前站点名/序号 |
| PlanTime / PlanRuns | 计划时间/趟次 |
| BusState | 车辆状态 |

---

## 快速开始

### 1. 获取 Token

```bash
curl -X POST http://www.dzcz.top:8008/api/dispatch/login \
  -H "Content-Type: application/json" \
  -d '{"username": "你的用户名", "password": "你的密码"}'
```

返回：
```json
{"code": 200, "data": {"token": "eyJ...", "expires_in": 86400, "username": "dispatch_admin"}}
```

### 2. 调用接口

**请求方法：GET**（除登录外全部 GET）

**请求头**：
```
Authorization: Bearer 你的token
```

> ⚠️ Bearer 后一个空格，token 不带尖括号。

---

## 接口列表

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| GET | `/health` | 否 | 健康检查 |
| POST | `/login` | 否 | 获取 JWT Token |
| GET | `/routes` | JWT | 线路列表 |
| GET | `/routes/{roadid}/bus-realtime` | JWT | 实时发车数据 |
| GET | `/routes/{roadid}/schedule` | JWT | 全天发班时刻表（排班计划） |
| GET | `/routes/{roadid}/stations` | JWT | 线路站点（支持上下行） |
| GET | `/routes/{roadid}/trajectory` | JWT | 线路站点轨迹（有序序列） |
| GET | `/routes/{roadid}/polyline` | JWT | 线路GPS画线轨迹（上下行分离） |
| GET | `/stations/lookup` | JWT | 按站名查经过的线路 |
| GET | `/routes/{roadid}/full` | JWT | 线路+实时+站点合并 |

---

## 详细字段说明

### POST /login

| 参数 | 类型 | 说明 |
|------|------|------|
| username | string | 用户名 |
| password | string | 密码 |

**响应**：`token`（JWT）、`expires_in`（秒）、`username`

---

### GET /routes

| 参数 | 类型 | 说明 |
|------|------|------|
| page | int | 页码，默认 0 |
| pagesize | int | 每页数量，默认 50 |

**响应字段**（每条线路）：

| 字段 | 说明 |
|------|------|
| `roadid` | 线路 ID（唯一标识） |
| `roadname` | 线路名称（如 601、602） |
| `roadcode` | 线路编码 |
| `firstsite` / `lastsite` | 起点站 / 终点站 |
| `upfirsttime` / `uplasttime` | 上行首班 / 末班时间（HH:MM） |
| `downfirsttime` / `downlasttime` | 下行首班 / 末班时间 |
| `upkilo` / `downkilo` | 上行 / 下行里程（km） |
| `upplantime` / `downplantime` | 计划发车间隔（-1=自动） |
| `maxtrip` | 最大班次 |
| `tripNum` | 当前班次 |
| `busNum` | 配车数 |
| `dispatchmode` | 调度模式（如"人工计划"） |
| `isimportant` | 是否重点线路（"重点线路"/"非重点线路"） |
| `ismonitor` | 是否监控（"监控"/""） |
| `autooperation` | 运营状态（如"营运线路"） |
| `recordstate` | 记录状态（"起草"/"已发布"） |
| `empcode` | 所属部门编码 |
| `belongto` | 所属单位编码 |
| `subName` | 所属公司全称（如"开平市国顺公共交通有限公司"） |
| `linefare` | 票价 |
| `persontime` | 客流 |
| `memo` | 备注 |
| `checker` / `checktime` | 审核人 / 审核时间 |
| `creatName` | 创建人 |
| `newdate` | 最后修改时间 |
| `scheduleStrategy` | 排班策略（JSON） |
| `threeShiftStrategy` | 三班制策略（JSON，含 dayshift/nightshift） |
| `id` | 记录 ID（内部） |
| `roadtype` | 线路类型 |
| `direction` | 方向 |
| `uptripcount` / `downtripcount` | 上行/下班次 |
| `upoutsite` / `downoutsite` | 上行/下起点站 |
| `upsum` / `downsum` | 上行/下里程合计 |

---

### GET /routes/{roadid}/bus-realtime

> ⚠️ 此接口返回**发车计划数据**（plantime）。车辆**实时GPS位置和方向**请查 58088 API。

| 参数 | 类型 | 说明 |
|------|------|------|
| roadid | string | 线路 ID |

**响应字段**（每辆车）：

| 字段 | 说明 |
|------|------|
| `busplate` | 车牌号（如 粤J56693） |
| `drivername` | 司机姓名 |
| `bustid` | 车辆内部 ID |
| `internalno` | 内部编号 |
| `plantime` | **计划发车时间**（HH:MM） |
| `plantocurrent` | 计划进度（如 `0/11`，已完成/总班次） |
| `planstatus` | 计划状态（1=有计划） |
| `busspeed` | 车速（km/h） |
| `stationno` | 当前站点序号 |
| `gpsValue` | GPS 坐标（`纬度,经度,精度`，十进制度） |
| `direction` | **行驶方向**（up=上行, down=下行，与58088的RoadType对应） |
| `workstatus` | 工作状态（0=未发车, 2=运行中） |
| `dispatchstatus` | 调度状态 |
| `dispatchtype` | 调度类型（1=自动, 0=手动） |
| `roadstatus` | 线路状态（0=正常, 2=进站, 3=终点站） |
| `devicestatus` | 设备状态码 |
| `servicestatus` | 服务状态码 |
| `sitestate` | 站点状态（0=非站点, 1=在站点） |

---

### GET /routes/{roadid}/stations

| 参数 | 类型 | 说明 |
|------|------|------|
| roadid | string | 线路 ID |
| direction | string | `up`=上行，`down`=下行，缺省=双向 |

**响应字段**（每个站点）：

| 字段 | 说明 |
|------|------|
| `siteName` | **站名** |
| `rangeno` | **站点序号**（字符串，1=起点） |
| `siteOrder` | ⚠️ 该字段返回 null，请用 `rangeno` |
| `sitedirection` | 方向（"上行"/"下行"） |
| `siteid` | 站点 ID |
| `roadid` | 所属线路 ID |
| `roadName` | 线路名称 |
| `coordinate` | GPS 坐标（度分格式：`N2219.3483,E11240.3361`） |
| `upgps` / `downgps` | 上行 / 下行 GPS 坐标（度分格式） |
| `reserve2` | **十进制经纬度**（如 `22.32587,112.68375`）— **地图连线推荐用此字段** |
| `sitemileage` | 里程（km） |
| `sitetime` | 停站时间（秒） |
| `entryAngle` / `exitAngle` | 进出站角度 |
| `railType` | 轨道类型 |
| `belongto` | 所属单位 |
| `subName` | 所属公司 |
| `firstsite` | 是否起点站（true/false） |

**GPS 坐标格式转换**：
```
度分格式 N2219.3483,E11240.3361
  = 北纬 22°19.3483'，东经 112°40.3361'
  = 十进制 22 + 19.3483/60 = 22.3225°, 112 + 40.3361/60 = 112.6723°
```
**直接用 `reserve2` 字段**（已是十进制经纬度），如 `22.32587,112.68375`。

---

### GET /routes/{roadid}/schedule（全天发班时刻表）

> 数据源：调度平台排班计划（`DhPschedulebtime`，按当日 billid 如 `20261223-001` 查询）。
> 返回当日**全部发车时刻**（含全部班次），不只是当前在线车辆。

| 参数 | 类型 | 说明 |
|------|------|------|
| roadid | string | 线路 ID（路径参数） |
| date | string | 可选，`YYYY-MM-DD`，默认今天 |

**响应字段**：

| 字段 | 说明 |
|------|------|
| `roadid` | 线路 ID |
| `date` | 日期（YYYY-MM-DD） |
| `billid` | 平台排班单号（如 `20261223-001`） |
| `count` | 当天发班总次数（上行+下行合计） |
| `upCount` / `downCount` | 上行/下行班次数 |
| `upTimes` | **上行发班时刻数组**（`HH:MM`，按时间升序） |
| `downTimes` | **下行发班时刻数组**（`HH:MM`，按时间升序） |
| `times` | 全天发班时刻数组（上行+下行合并，升序） |
| `tracks` | 按班次号(tracksNo)分组的时刻：`[{tracksNo, times: [HH:MM, ...]}]` |

**方向判定规则**：平台 `bustime1..25` 列号奇偶 = 方向（**奇数列 1,3,5...=上行，偶数列 2,4,6...=下行**，平台排班页面明文规则）。
`upTimes` / `downTimes` 已按此拆分（`times` 为双向合并）。

**示例**（605 路，2026-12-23）：
- `count: 69`，`upCount: 34`，`downCount: 35`
- `upTimes`: 06:20 → 20:55（34 班）
- `downTimes`: 06:20 → 21:00（35 班）
- `tracks: [{tracksNo: 1, times: ["06:20","06:20","15:40","15:05"]}, ...]`

> 结果有 10 分钟内存缓存，减少平台请求。

---

### GET /routes/{roadid}/trajectory（线路轨迹）

| 参数 | 类型 | 说明 |
|------|------|------|
| roadid | string | 线路 ID |

**响应字段**：

| 字段 | 说明 |
|------|------|
| `roadid` | 线路 ID |
| `up` | **上行站点序列**（有序数组） |
| `up_count` | 上行站点数 |
| `down` | **下行站点序列**（有序数组） |
| `down_count` | 下行站点数 |

**站点数组每项**：

| 字段 | 说明 |
|------|------|
| `siteid` | 站点 ID |
| `sitename` | 站名 |
| `order` | 站点序号（1=起点） |

> 方向与 `/stations?direction=` 一致：`up`=上行（如 605 义祠站→开平南站），`down`=下行。
> （已修正：此前 up/down 与 `/stations` 相反，因平台 initRunDiagarmJson 的 `siteup`/`sitedown` 命名与 BsRoadsite 相反）

**返回示例**：
```json
{
  "code": 200,
  "data": {
    "roadid": "190814222909234",
    "up_count": 43,
    "up": [
      {"siteid": "U230326154715955", "sitename": "赤坎古镇", "order": 1},
      {"siteid": "U230326154715785", "sitename": "赤坎古镇景区正门", "order": 2}
    ],
    "down_count": 46,
    "down": [
      {"siteid": "D190726232211907", "sitename": "义祠站", "order": 1}
    ]
  }
}
```

**地图连线用法**：
1. 调 `/polyline` 直接获取道路 GPS 轨迹（推荐，精确到道路级）
2. 或调 `/stations` 获取站点坐标（用 `reserve2` 字段）连线

---

### GET /stations/lookup（按站名查线路）

| 参数 | 类型 | 说明 |
|------|------|------|
| name | string | 站名（如"义祠站"） |

**响应字段**：

| 字段 | 说明 |
|------|------|
| `site_name` | 站名 |
| `route_count` | 经过的线路数 |
| `routes` | 线路列表 |
| `routes[].roadid` | 线路 ID |
| `routes[].roadname` | 线路名称 |
| `routes[].directions` | **经过方向**（["上行", "下行"]） |

---

### GET /routes/{roadid}/polyline（线路GPS画线轨迹，上下行分离）

> 数据源：本地 GPS 画线数据库（43 条线路，143,463 个精确道路级坐标点，上下行分离）。

| 参数 | 类型 | 说明 |
|------|------|------|
| roadid | string | 线路 ID |
| direction | string | `up`/`down`（可选，不传返回全部方向） |

**响应字段**：

| 字段 | 说明 |
|------|------|
| `roadid` | 线路 ID |
| `roadname` | 线路名称 |
| `dataDate` | 数据采集日期 |
| `availableDirections` | 可用方向数组 `["up","down"]` 或 `["up"]` |
| `directions` | 按方向分组的轨迹数据（见下方结构） |
| `points` | 向后兼容：扁平坐标数组 `[{lng, lat, seq, time}]`（取第一个可用方向） |
| `count` | 扁平坐标数 |

**directions 结构**（每个方向）：

| 字段 | 说明 |
|------|------|
| `label` | 中文方向（上行/下行） |
| `pointCount` | 该方向点数 |
| `segmentCount` | 分段数（通常 1，635 为 5） |
| `segments` | 分段数组（见下方） |

**segments 结构**（每个分段）：

| 字段 | 说明 |
|------|------|
| `segmentNo` | 分段号（1..N） |
| `points` | 有序坐标点 `[{seq, time, lng, lat}]` |

**特殊线路说明**：
- **6 条仅上行线路**（610A/610B/612A/615/633A/义祠至风采实验学校）：`availableDirections: ["up"]`，无下行数据
- **635**：当天多次往返，上行/下行各分 5 段（`segmentCount: 5`）。**不要跨段连线**，段间是候班/再次发车
- **631/632**（环线）：作为单方向 `up` 返回（631=869点，632=1436点），`availableDirections: ["up"]`

**坐标格式**：十进制经纬度（`lng`=经度 112.26~112.81, `lat`=纬度 22.03~22.65），保留 6 位小数

**地图画线用法**：
```javascript
// Leaflet — 按方向和分段画线
const dir = data.directions.up  // 或 data.directions.down
dir.segments.forEach(seg => {
  L.polyline(seg.points.map(p => [p.lat, p.lng]), {
    color: '#1890ff', weight: 6
  }).addTo(map)
})

// 仅画单方向
const pts = data.directions.up.segments.flatMap(s => s.points)
L.polyline(pts.map(p => [p.lat, p.lng]), {color: '#1890ff', weight: 6}).addTo(map)
```

---

### GET /routes/{roadid}/full

返回三合一数据：

| 字段 | 说明 |
|------|------|
| `route` | 线路信息（同 /routes 单条字段） |
| `buses` | 实时车辆列表（同 /bus-realtime） |
| `bus_count` | 车辆数 |
| `stations` | 站点列表（同 /stations） |
| `station_count` | 站点数 |

---

## 错误码

| 码 | 说明 |
|----|------|
| 200 | 成功 |
| 400 | 参数错误 |
| 401 | 认证失败（缺少/过期 Token） |
| 502 | 调度平台数据获取失败 |

## Token 有效期
默认 24 小时（86400 秒）。
