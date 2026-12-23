"""
调度平台 API 路由定义
所有需要认证的端点使用 @token_required 装饰器
"""
import time

from flask import Blueprint, request, jsonify

from .auth import token_required, generate_token, verify_password
from .platform_client import dispatch_client

_schedule_cache = {}
_SCHEDULE_CACHE_TTL = 600

dispatch_bp = Blueprint('dispatch', __name__, url_prefix='/api/dispatch')


def _ok(data, message='success'):
    return jsonify({"code": 200, "message": message, "data": data})


def _err(code, message):
    return jsonify({"code": code, "message": message, "data": None}), code


# ==================== 认证 ====================

@dispatch_bp.route('/login', methods=['POST'])
def api_login():
    """
    API 登录 — 获取 JWT Token
    请求体: {"username": "...", "password": "..."}
    返回:   {"code": 200, "data": {"token": "...", "expires_in": 86400}}
    """
    data = request.get_json(silent=True) or {}
    username = (data.get('username') or request.args.get('username', '')).strip()
    password = data.get('password') or request.args.get('password', '')

    if not username or not password:
        return _err(400, '用户名和密码不能为空')

    if not verify_password(username, password):
        return _err(401, '用户名或密码错误')

    token = generate_token(username)
    from .config import JWT_EXPIRY
    return _ok({
        'token': token,
        'expires_in': JWT_EXPIRY,
        'username': username,
    }, '登录成功')


# ==================== 线路信息 ====================

@dispatch_bp.route('/routes', methods=['GET'])
@token_required
def api_get_routes():
    """
    获取线路列表（需 JWT 认证）
    查询参数: page (默认0), pagesize (默认50)
    返回: 48条线路的完整信息
    """
    page = request.args.get('page', 0, type=int)
    pagesize = request.args.get('pagesize', 50, type=int)

    routes = dispatch_client.get_routes(page=page, pagesize=pagesize)
    if routes is None:
        return _err(502, '调度平台数据获取失败，请稍后重试')

    return _ok({
        'routes': routes,
        'count': len(routes),
        'page': page,
        'pagesize': pagesize,
    })


# ==================== 实时发车 ====================

@dispatch_bp.route('/routes/<roadid>/bus-realtime', methods=['GET'])
@token_required
def api_get_bus_realtime(roadid):
    """
    获取指定线路的实时发车数据（需 JWT 认证）
    路径参数: roadid — 线路ID
    返回: 该线路当前所有在运行车辆的实时数据
    """
    buses = dispatch_client.get_bus_realtime(roadid)
    if buses is None:
        return _err(502, '调度平台数据获取失败，请稍后重试')

    # 用 BsRoadsite 站点数推断每辆车的方向
    try:
        up_stations = dispatch_client.get_stations(roadid=roadid, roadtype=2) or []
        down_stations = dispatch_client.get_stations(roadid=roadid, roadtype=1) or []
        up_count = len(up_stations)
        down_count = len(down_stations)
        for b in buses:
            sno = int(b.get('stationno', 0) or 0)
            if sno > 0:
                if sno >= down_count and up_count > 0:
                    b['direction'] = 'up'
                elif sno >= up_count and down_count > 0:
                    b['direction'] = 'down'
                else:
                    up_name = up_stations[sno].get('siteName', '') if sno < up_count else ''
                    down_name = down_stations[sno].get('siteName', '') if sno < down_count else ''
                    b['direction'] = 'up' if up_name and not down_name else 'down'
            else:
                b['direction'] = ''
    except Exception:
        for b in buses:
            b['direction'] = ''

    return _ok({
        'roadid': roadid,
        'buses': buses,
        'count': len(buses),
    })


@dispatch_bp.route('/routes/<roadid>/schedule', methods=['GET'])
@token_required
def api_get_route_schedule(roadid):
    """
    获取线路全天发班时刻表（需 JWT 认证）
    查询参数: date=YYYY-MM-DD（可选，默认今天）
    数据源: 调度平台排班计划（DhPschedulebtime）
    """
    date_str = request.args.get('date', '').strip()
    cache_key = (roadid, date_str or 'today')
    now = time.time()
    cached = _schedule_cache.get(cache_key)
    if cached and now - cached[0] < _SCHEDULE_CACHE_TTL:
        return _ok(cached[1])

    data = dispatch_client.get_route_schedule(roadid, date_str or None)
    if data is None:
        return _err(502, '调度平台排班数据获取失败，请稍后重试')
    _schedule_cache[cache_key] = (now, data)
    return _ok(data)


# ==================== 线路详情 + 实时 ====================

@dispatch_bp.route('/routes/<roadid>/full', methods=['GET'])
@token_required
def api_get_route_full(roadid):
    """
    获取线路详情 + 实时发车数据（合并返回，需 JWT 认证）
    路径参数: roadid — 线路ID
    返回: {route: 线路信息, buses: 实时车辆列表, bus_count: 车辆数}
    """
    result = dispatch_client.get_route_full(roadid)
    if result is None:
        return _err(502, '调度平台数据获取失败或线路不存在')

    return _ok(result)


# ==================== 站点信息 ====================

@dispatch_bp.route('/routes/<roadid>/stations', methods=['GET'])
@token_required
def api_get_route_stations(roadid):
    """
    获取指定线路的站点列表（需 JWT 认证）
    查询参数: direction (up/down，可选，缺省返回双向)
    """
    direction = request.args.get('direction', '')
    roadtype = 1 if direction == 'down' else (2 if direction == 'up' else None)
    stations = dispatch_client.get_stations(roadid=roadid, roadtype=roadtype)
    if stations is None:
        return _err(502, '调度平台数据获取失败')
    return _ok({'roadid': roadid, 'stations': stations, 'count': len(stations)})


# ==================== 线路轨迹 ====================

@dispatch_bp.route('/routes/<roadid>/trajectory', methods=['GET'])
@token_required
def api_get_route_trajectory(roadid):
    """
    获取线路站点轨迹（上行+下行站点序列）（需 JWT 认证）
    """
    result = dispatch_client.get_route_trajectory(roadid)
    if result is None:
        return _err(502, '调度平台数据获取失败')
    return _ok(result)


@dispatch_bp.route('/routes/<roadid>/polyline', methods=['GET'])
@token_required
def api_get_route_polyline(roadid):
    """
    获取线路 GPS 画线轨迹（上下行分离，需 Token）
    查询参数: direction=up|down（可选，不传返回全部方向）
    数据源: route_gps_points 表（从线路画线_上下行分离.xlsx 导入）
    """
    from datetime import datetime
    from collections import defaultdict
    from models import db as _db
    from dispatch_api.models_gps import RouteGpsMeta, RouteGpsPoint

    dir_filter = request.args.get('direction', '')

    # 查元信息
    metas = RouteGpsMeta.query.filter_by(roadid=roadid).all()
    if not metas:
        return _ok({'roadid': roadid, 'roadname': '', 'dataDate': None,
                     'availableDirections': [], 'directions': {}, 'points': [], 'count': 0})

    meta_by_dir = {m.direction: m for m in metas}
    available = sorted(meta_by_dir.keys(), key=lambda d: 0 if d == 'up' else 1)

    # 查点数据
    q = RouteGpsPoint.query.filter_by(roadid=roadid)
    if dir_filter in ('up', 'down'):
        q = q.filter_by(direction=dir_filter)
    points = q.order_by(RouteGpsPoint.direction, RouteGpsPoint.segment_no, RouteGpsPoint.seq).all()

    # 按方向+分段组织
    dirs = {}
    dirs_to_build = [dir_filter] if dir_filter in ('up', 'down') else ['up', 'down']
    for d in dirs_to_build:
        if d not in meta_by_dir:
            continue
        m = meta_by_dir[d]
        dir_pts = [p for p in points if p.direction == d]
        seg_map = defaultdict(list)
        for p in dir_pts:
            seg_map[p.segment_no].append(p)
        segments = []
        for seg_no in sorted(seg_map.keys()):
            seg_pts = sorted(seg_map[seg_no], key=lambda x: x.seq)
            segments.append({
                'segmentNo': seg_no,
                'points': [{'seq': p.seq, 'time': p.captured_at.strftime('%Y-%m-%d %H:%M:%S'),
                            'lng': float(p.lon), 'lat': float(p.lat)} for p in seg_pts]
            })
        dirs[d] = {
            'label': '上行' if d == 'up' else '下行',
            'pointCount': m.point_count,
            'segmentCount': m.segment_count,
            'segments': segments,
        }

    # 向后兼容：扁平 points 数组（取第一个可用方向）
    flat = []
    for d in available:
        if d in dirs:
            for seg in dirs[d]['segments']:
                flat.extend(seg['points'])
            break

    first_meta = metas[0]
    return _ok({
        'roadid': roadid,
        'roadname': first_meta.roadname or '',
        'dataDate': first_meta.data_date.isoformat() if first_meta.data_date else None,
        'availableDirections': available,
        'directions': dirs,
        'points': flat,
        'count': len(flat),
    })


# ==================== 站点查线路 ====================

@dispatch_bp.route('/stations/lookup', methods=['GET'])
@token_required
def api_lookup_routes_by_site():
    """
    按站名查找经过该站点的所有线路（需 Token）
    查询参数: name=站名
    """
    name = request.args.get('name', '')
    if not name:
        return _err(400, '请提供站名')
    routes = dispatch_client.lookup_routes_by_site(name)
    if routes is None:
        routes = []
    return _ok({'site_name': name, 'route_count': len(routes), 'routes': routes})


# ==================== 调用日志 ====================

@dispatch_bp.route('/logs', methods=['GET'])
@token_required
def api_get_logs():
    """获取API调用记录（需 Token）"""
    page = request.args.get('page', 1, type=int)
    page_size = request.args.get('page_size', 50, type=int)
    endpoint = request.args.get('endpoint', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')

    from .api_log import ApiLog
    query = ApiLog.query
    if endpoint:
        query = query.filter(ApiLog.endpoint.like(f'%{endpoint}%'))
    if start_date:
        query = query.filter(ApiLog.created_at >= start_date)
    if end_date:
        query = query.filter(ApiLog.created_at <= end_date + ' 23:59:59')

    total = query.count()
    logs = query.order_by(ApiLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return _ok({'total': total, 'page': page, 'page_size': page_size, 'list': [l.to_dict() for l in logs]})


@dispatch_bp.route('/logs/stats', methods=['GET'])
@token_required
def api_get_log_stats():
    """获取API访问量统计（需 Token）"""
    from sqlalchemy import func
    from .api_log import ApiLog
    from datetime import datetime as _dt

    group = request.args.get('group', 'hour')  # hour | day
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')

    query = ApiLog.query
    if start_date:
        query = query.filter(ApiLog.created_at >= start_date)
    if end_date:
        query = query.filter(ApiLog.created_at <= end_date + ' 23:59:59')

    if group == 'day':
        label = func.date_format(ApiLog.created_at, '%Y-%m-%d')
    else:
        label = func.date_format(ApiLog.created_at, '%Y-%m-%d %H:00')

    rows = query.with_entities(
        label.label('time_label'),
        func.count(ApiLog.id).label('count'),
        func.avg(ApiLog.duration_ms).label('avg_ms')
    ).group_by(label).order_by(label).all()

    return _ok({
        'group': group,
        'stats': [{'time': str(r.time_label), 'count': r.count, 'avg_ms': round(r.avg_ms or 0)} for r in rows]
    })


# ==================== 健康检查 ====================

@dispatch_bp.route('/health', methods=['GET'])
def api_health():
    """健康检查 — 无需认证"""
    return _ok({'status': 'ok', 'service': 'dispatch-api'})
