"""
调度平台 HTTP 客户端
封装智能公交综合信息管理系统（巴士在线）的登录和数据获取
线程安全，自动会话管理和重连
"""
import time
import threading
import logging
import requests
import urllib.request

from .config import (
    PLATFORM_BASE_URL, PLATFORM_BASE64_USER, PLATFORM_BASE64_PASS,
    PLATFORM_CAPTCHA_BYPASS, PLATFORM_LOGIN_URL, PLATFORM_USER_AGENT,
    PLATFORM_ROAD_LIST_URL, PLATFORM_BUS_REALTIME_URL, PLATFORM_FORWARD_HOST,
)

logger = logging.getLogger(__name__)


class DispatchClient:
    """调度平台客户端 — 线程安全单例"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': PLATFORM_USER_AGENT,
            'Accept': 'application/json, text/javascript, */*; q=0.01',
            'X-Requested-With': 'XMLHttpRequest',
        })
        if PLATFORM_FORWARD_HOST:
            self._session.headers['Host'] = PLATFORM_FORWARD_HOST
        self._logged_in = False
        self._login_lock = threading.Lock()
        self._last_login_time = 0

    def _login(self) -> bool:
        """登录调度平台，获取 SHIRO-JSESSID"""
        try:
            # 先访问首页触发 WAF 放行 + 获取初始 cookie
            # 注意：allow_redirects=False，因为服务器重定向会丢掉 :9520 端口
            self._session.get(
                f'{PLATFORM_BASE_URL}/login.koala',
                timeout=15,
                allow_redirects=False,
            )
            # POST 登录
            resp = self._session.post(
                f'{PLATFORM_BASE_URL}{PLATFORM_LOGIN_URL}',
                data={
                    'username': PLATFORM_BASE64_USER,
                    'password': PLATFORM_BASE64_PASS,
                    'jCaptchaCode': PLATFORM_CAPTCHA_BYPASS,
                },
                timeout=15,
                allow_redirects=False,
            )
            result = resp.json()
            if result.get('success'):
                self._logged_in = True
                self._last_login_time = time.time()
                logger.info("调度平台登录成功")
                return True
            else:
                logger.error("调度平台登录失败: %s", result)
                return False
        except Exception as e:
            logger.error("调度平台登录异常: %s", e)
            return False

    def _ensure_session(self) -> bool:
        """确保已登录；session 过期时自动重新登录"""
        with self._login_lock:
            if self._logged_in and (time.time() - self._last_login_time) < 3600:
                return True
            return self._login()

    def _request(self, url_path: str, max_retries: int = 2) -> dict | list | None:
        """带自动重登录的 GET 请求"""
        for attempt in range(max_retries + 1):
            if not self._ensure_session():
                if attempt < max_retries:
                    time.sleep(1)
                    continue
                return None
            try:
                resp = self._session.get(
                    f'{PLATFORM_BASE_URL}{url_path}',
                    timeout=20,
                )
                if resp.status_code == 200:
                    return resp.json()
                elif resp.status_code in (302, 401, 403):
                    # session 失效，重新登录
                    self._logged_in = False
                    if attempt < max_retries:
                        continue
                logger.warning("调度平台请求失败 [%s] %s", resp.status_code, url_path)
                return None
            except Exception as e:
                logger.error("调度平台请求异常: %s", e)
                if attempt < max_retries:
                    time.sleep(1)
                    continue
                return None
        return None

    # ---------- 公开接口 ----------

    def get_routes(self, page: int = 0, pagesize: int = 50) -> list | None:
        """
        获取线路列表
        :param page: 页码（从 0 开始）
        :param pagesize: 每页条数
        :return: 线路列表 [{roadid, roadname, firstsite, lastsite, ...}, ...]
        """
        path = f'/BsRoadinfo/pageJson.koala?page={page}&pagesize={pagesize}'
        result = self._request(path)
        if isinstance(result, dict) and 'data' in result:
            return result['data']
        return result if isinstance(result, list) else None

    def get_bus_realtime(self, roadid: str) -> list | None:
        """
        获取指定线路的实时发车数据
        :param roadid: 线路ID
        :return: 车辆实时数据 [{busplate, drivername, plantime, gpsValue, ...}, ...]
        """
        ts = int(time.time() * 1000)
        path = PLATFORM_BUS_REALTIME_URL.format(roadid=roadid, timestamp=ts)
        result = self._request(path)
        if isinstance(result, str):
            # 返回值是 JSON 字符串，再解一层
            import json
            try:
                return json.loads(result)
            except (json.JSONDecodeError, TypeError):
                return None
        return result if isinstance(result, list) else None

    def get_stations(self, roadid: str, roadtype: int = None) -> list | None:
        """
        获取线路站点列表（BsRoadsite 接口）
        :param roadid: 线路ID（必填）
        :param roadtype: 方向（1=下行，2=上行，None=全部）
        :return: 站点列表 [{siteName, sitedirection, rangeno, coordinate, reserve2, ...}, ...]
        """
        types = [roadtype] if roadtype else [1, 2]
        stations = []
        for rt in types:
            path = f'/BsRoadsite/pageJson.koala?roadtype={rt}&roadid={roadid}&page=0&pagesize=200'
            result = self._request(path)
            if isinstance(result, dict) and 'data' in result:
                stations.extend(result['data'])
            elif isinstance(result, list):
                stations.extend(result)
        # 过滤无效站点（站名为空或仅含点号）
        stations = [st for st in stations if st.get('siteName') and st['siteName'].strip('.').strip()]
        return stations if stations else None

    def lookup_routes_by_site(self, site_name: str) -> list | None:
        """
        按站名查找经过该站点的所有线路（BsRoadsite siteName 查询）
        :param site_name: 站名（如"义祠站"）
        :return: [{roadid, roadname, directions: [上行/下行]}, ...]
        """
        from collections import defaultdict
        import urllib.parse
        encoded = urllib.parse.quote(site_name)
        all_items = []
        page = 0
        while True:
            path = f'/BsRoadsite/pageJson.koala?page={page}&pagesize=200&siteName={encoded}'
            result = self._request(path)
            if not isinstance(result, dict) or 'data' not in result:
                break
            items = result['data']
            if not items:
                break
            all_items.extend(items)
            if len(items) < 200:
                break
            page += 1

        routes = defaultdict(lambda: {'roadid': '', 'roadname': '', 'directions': []})
        for st in all_items:
            rid = st.get('roadid')
            if not rid:
                continue
            name = st.get('roadName', '')
            d = st.get('sitedirection', '')
            if rid not in routes:
                routes[rid] = {'roadid': rid, 'roadname': name, 'directions': []}
            if d and d not in routes[rid]['directions']:
                routes[rid]['directions'].append(d)

        return list(routes.values()) if routes else None

    def get_route_polyline(self, roadid: str, roadtype: int = 1) -> list | None:
        """
        获取线路道路GPS轨迹（BsRoadline 接口）
        :param roadid: 线路ID
        :param roadtype: 方向（1=下行，2=上行，默认1）
        :return: [{lng, lat, order}, ...] 有序路径坐标
        """
        points = []
        page = 0
        while True:
            path = f'/BsRoadline/pageJson.koala?roadid={roadid}&billtype={roadtype}&page={page}&pagesize=500'
            result = self._request(path)
            if not isinstance(result, dict) or 'data' not in result:
                break
            items = result['data']
            if not items:
                break
            for item in items:
                gps = item.get('reserve2', '')
                if gps and ',' in gps:
                    parts = gps.split(',')
                    try:
                        lat, lng = float(parts[0]), float(parts[1])
                        points.append({'lng': lng, 'lat': lat, 'order': item.get('gpsorder', 0)})
                    except ValueError:
                        continue
            if len(items) < 500:
                break
            page += 1
        
        points.sort(key=lambda x: int(x['order']) if isinstance(x['order'], (int, float, str)) and str(x['order']).lstrip('-').isdigit() else 0)
        return points if points else None

    def get_route_trajectory(self, roadid: str) -> dict | None:
        """
        获取线路站点轨迹（上行+下行站点序列）
        :return: {up: [{siteid, sitename, order}], down: [{siteid, sitename, order}], up_count, down_count}
        """
        import json as _json
        ts = int(time.time() * 1000)
        path = f'/BsBusinfo/initRunDiagarmJson.koala?roadid={roadid}&nocache={ts}'
        result = self._request(path)
        if isinstance(result, str):
            try:
                result = _json.loads(result)
            except (ValueError, TypeError):
                return None
        if isinstance(result, str):
            try:
                result = _json.loads(result)
            except (ValueError, TypeError):
                return None
        if not isinstance(result, dict):
            return None
        msg = result.get('msg', [])
        if not msg or not isinstance(msg, list):
            return None
        data = msg[0]

        def _parse_stations(raw):
            stations = []
            for item in (raw or '').split('|'):
                parts = item.split(',')
                if len(parts) >= 3:
                    stations.append({
                        'siteid': parts[0].strip(),
                        'sitename': parts[1].strip(),
                        'order': int(parts[2]) if parts[2].isdigit() else 0,
                    })
            return sorted(stations, key=lambda x: x['order'])

        # 注意: 平台 initRunDiagarmJson 的 siteup/sitedown 命名与 BsRoadsite 方向相反
        # (已用 605/601/602 验证: siteup == stations?direction=down)
        up = _parse_stations(data.get('sitedown', ''))
        down = _parse_stations(data.get('siteup', ''))
        return {
            'roadid': roadid,
            'up': up,
            'down': down,
            'up_count': len(up),
            'down_count': len(down),
        }

    def get_route_full(self, roadid: str) -> dict | None:
        """
        获取线路详情 + 实时发车数据（合并返回）
        :param roadid: 线路ID
        :return: {route: {...}, buses: [...]}
        """
        routes = self.get_routes()
        if not routes:
            return None
        route_info = None
        for r in routes:
            if str(r.get('roadid')) == str(roadid):
                route_info = r
                break
        if not route_info:
            return None
        buses = self.get_bus_realtime(roadid) or []
        stations = self.get_stations(roadid=roadid) or []
        return {
            'route': route_info,
            'buses': buses,
            'bus_count': len(buses),
            'stations': stations,
            'station_count': len(stations),
        }

    def get_route_schedule(self, roadid: str, date_str: str = None) -> dict | None:
        """
        获取线路全天发班时刻表（排班计划）
        数据源: DhPschedulebtime/pageJson.koala（按当日 billid 过滤）
        :param roadid: 线路ID
        :param date_str: YYYY-MM-DD，默认今天
        :return: {roadid, date, billid, count, times, tracks}
        """
        from datetime import datetime as _dt
        if not date_str:
            date_str = _dt.now().strftime('%Y-%m-%d')
        ymd = date_str.replace('-', '')
        rows = []
        billid = None
        for seq in range(1, 6):
            billid = f'{ymd}-{seq:03d}'
            path = (f'/DhPschedulebtime/pageJson.koala?page=0&pagesize=200'
                    f'&roadid={roadid}&billid={billid}')
            result = self._request(path)
            if isinstance(result, dict):
                rows = result.get('data') or []
                if rows:
                    break
        if not rows:
            return None

        # 平台规则: bustime 列号奇偶 = 方向（奇数列=上行，偶数列=下行）
        tracks = []
        all_times = []
        up_times = []
        down_times = []
        for r in rows:
            cells = []
            for i in range(1, 26):
                t = r.get(f'bustime{i}')
                if t:
                    direction = 'up' if i % 2 == 1 else 'down'
                    cells.append({'col': i, 'time': t, 'direction': direction})
            times = [c['time'] for c in cells]
            tracks.append({
                'tracksNo': int(r.get('tracksno') or 0),
                'times': times,
            })
            all_times.extend(times)
            up_times.extend(c['time'] for c in cells if c['direction'] == 'up')
            down_times.extend(c['time'] for c in cells if c['direction'] == 'down')
        tracks.sort(key=lambda x: x['tracksNo'])
        all_times.sort()
        up_times.sort()
        down_times.sort()
        return {
            'roadid': roadid,
            'date': date_str,
            'billid': billid,
            'count': len(all_times),
            'times': all_times,
            'upTimes': up_times,
            'downTimes': down_times,
            'upCount': len(up_times),
            'downCount': len(down_times),
            'tracks': tracks,
        }


# 全局单例
dispatch_client = DispatchClient()
