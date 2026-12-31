from flask import Flask, request, jsonify, session, redirect
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config
from models import db, User, Driver, Vehicle, VehicleCompany, Task, TaskVehicle, LocationLaborRate, Client, ClientContact, ScheduleConfirmation, ConfirmationSnapshot, LongRentalContract, LongRentalBill, SystemConfig, ApprovalFlow, ApprovalStep, LoginLog
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, date
from functools import wraps
import json
import time
import uuid
import hashlib
import base64
import urllib.request
import urllib.parse
import urllib.error
from sqlalchemy.orm import selectinload
import sys as _sys
_sys.path.insert(0, '/home/xxb/c_car_web')
from dispatch_api import dispatch_bp
from dispatch_api.api_log import init_api_logging, ApiLog
from utils.wx_work import WxWorkClient, format_confirm_message, format_external_confirm_message, get_userinfo_by_code, get_user_detail

def decrypt_yzj_callback(encrypted_data, developer_key):
    """
    解密云之家回调数据
    encrypted_data: Base64编码的加密数据
    developer_key: 开发者key（16位字符）
    返回解密后的JSON数据

    根据云之家JAVA DEMO，使用 AES/ECB/PKCS5Padding 模式
    """
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    try:
        # AES密钥 = 开发者key的UTF-8字节
        aes_key = developer_key.encode('utf-8')

        # Base64解码
        encrypted_bytes = base64.b64decode(encrypted_data)

        # AES-ECB解密（云之家JAVA DEMO使用的是AES默认模式，即ECB）
        cipher = Cipher(algorithms.AES(aes_key), modes.ECB())
        decryptor = cipher.decryptor()
        decrypted = decryptor.update(encrypted_bytes) + decryptor.finalize()

        # 去除PKCS7 padding
        pad_len = decrypted[-1]
        if 1 <= pad_len <= 16:
            decrypted = decrypted[:-pad_len]

        # 解析为JSON
        text = decrypted.decode('utf-8')
        return json.loads(text)

    except Exception as e:
        app.logger.error(f"解密云之家回调数据失败: {e}")
        return None

app = Flask(__name__)
app.register_blueprint(dispatch_bp)
init_api_logging(app)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.from_object(Config)
CORS(app, supports_credentials=True)
db.init_app(app)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'code': 401, 'msg': '请先登录'}), 401
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'code': 401, 'msg': '请先登录'}), 401
        user = User.query.get(session['user_id'])
        if not user or user.role != 'admin':
            return jsonify({'code': 403, 'msg': '需要管理员权限'}), 403
        return f(*args, **kwargs)
    return decorated


def permission_required(*perms):
    """Check if user has at least one of the specified permissions."""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if 'user_id' not in session:
                return jsonify({'code': 401, 'msg': '请先登录'}), 401
            user = User.query.get(session['user_id'])
            if not user:
                return jsonify({'code': 401, 'msg': '请先登录'}), 401
            if user.role == 'admin':
                return f(*args, **kwargs)
            user_perms = user.get_permissions()
            if any(p in user_perms for p in perms):
                return f(*args, **kwargs)
            return jsonify({'code': 403, 'msg': '权限不足'}), 403
        return decorated
    return decorator


# ==================== Auth ====================

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get('username', '').strip()
    password = data.get('password', '')
    if not username or not password:
        return jsonify({'code': 400, 'msg': '用户名和密码不能为空'})
    user = User.query.filter_by(username=username).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({'code': 401, 'msg': '用户名或密码错误'})
    session['user_id'] = user.id
    try:
        log = LoginLog(user_id=user.id, username=user.username, action='login',
                       ip=request.remote_addr or '', user_agent=request.headers.get('User-Agent', '')[:255])
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()
    return jsonify({'code': 200, 'msg': '登录成功', 'data': user.to_dict()})


@app.route('/api/logout', methods=['POST'])
def logout():
    uid = session.get('user_id')
    if uid:
        try:
            u = User.query.get(uid)
            log = LoginLog(user_id=uid, username=u.username if u else '', action='logout',
                           ip=request.remote_addr or '', user_agent=request.headers.get('User-Agent', '')[:255])
            db.session.add(log)
            db.session.commit()
        except Exception:
            db.session.rollback()
    session.pop('user_id', None)
    return jsonify({'code': 200, 'msg': '已退出登录'})


@app.route('/api/login-logs', methods=['GET'])
@admin_required
def list_login_logs():
    username = request.args.get('username', '')
    action = request.args.get('action', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')
    page = request.args.get('page', 1, type=int)
    page_size = request.args.get('page_size', 50, type=int)

    query = LoginLog.query
    if username:
        query = query.filter(LoginLog.username.like(f'%{username}%'))
    if action:
        query = query.filter(LoginLog.action == action)
    if start_date:
        query = query.filter(LoginLog.created_at >= start_date)
    if end_date:
        query = query.filter(LoginLog.created_at <= end_date + ' 23:59:59')

    total = query.count()
    logs = query.order_by(LoginLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return jsonify({'code': 200, 'data': {
        'total': total,
        'page': page,
        'page_size': page_size,
        'list': [l.to_dict() for l in logs]
    }})


@app.route('/api/user/info', methods=['GET'])
@login_required
def user_info():
    user = User.query.get(session['user_id'])
    return jsonify({'code': 200, 'data': user.to_dict()})


@app.route('/api/user/settings', methods=['PUT'])
@login_required
def update_user_settings():
    """更新当前用户的个人设置（OpenID、发送人账号）"""
    user = User.query.get(session['user_id'])
    data = request.get_json()
    if 'yunzhijia_openid' in data:
        user.yunzhijia_openid = data.get('yunzhijia_openid', '').strip()
    if 'wx_sender' in data:
        user.wx_sender = data.get('wx_sender', '').strip()
    if 'yunzhijia_openid' in data:
        user.yunzhijia_openid = data.get('yunzhijia_openid', '').strip()
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': user.to_dict()})


# ==================== User Management (Admin) ====================

@app.route('/api/users', methods=['GET'])
@admin_required
def list_users():
    users = User.query.all()
    return jsonify({'code': 200, 'data': [u.to_dict() for u in users]})


@app.route('/api/users', methods=['POST'])
@admin_required
def create_user():
    data = request.get_json()
    username = data.get('username', '').strip()
    password = data.get('password', '')
    role = data.get('role', 'user')
    permissions = data.get('permissions', [])
    if not username or not password:
        return jsonify({'code': 400, 'msg': '用户名和密码不能为空'})
    if User.query.filter_by(username=username).first():
        return jsonify({'code': 400, 'msg': '用户名已存在'})
    user = User(
        username=username,
        password_hash=generate_password_hash(password),
        role=role
    )
    user.set_permissions(permissions)
    db.session.add(user)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': user.to_dict()})


@app.route('/api/users/<int:user_id>', methods=['PUT'])
@admin_required
def update_user(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({'code': 404, 'msg': '用户不存在'})
    data = request.get_json()
    if 'username' in data:
        user.username = data['username']
    if 'password' in data and data['password']:
        user.password_hash = generate_password_hash(data['password'])
    if 'role' in data:
        user.role = data['role']
    if 'permissions' in data:
        user.set_permissions(data['permissions'])
    if 'wx_sender' in data:
        user.wx_sender = data.get('wx_sender', '').strip()
    if 'yunzhijia_openid' in data:
        user.yunzhijia_openid = data.get('yunzhijia_openid', '').strip()
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': user.to_dict()})


@app.route('/api/users/<int:user_id>', methods=['DELETE'])
@admin_required
def delete_user(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({'code': 404, 'msg': '用户不存在'})
    if user.id == session['user_id']:
        return jsonify({'code': 400, 'msg': '不能删除自己'})
    db.session.delete(user)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Drivers ====================

@app.route('/api/drivers', methods=['GET'])
@login_required
def list_drivers():
    drivers = Driver.query.all()
    return jsonify({'code': 200, 'data': [d.to_dict() for d in drivers]})


@app.route('/api/drivers', methods=['POST'])
@login_required
def create_driver():
    data = request.get_json()
    driver = Driver(
        name=data.get('name', ''),
        phone=data.get('phone', ''),
        status=data.get('status', 'available')
    )
    db.session.add(driver)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': driver.to_dict()})


@app.route('/api/drivers/<int:driver_id>', methods=['PUT'])
@login_required
def update_driver(driver_id):
    driver = Driver.query.get(driver_id)
    if not driver:
        return jsonify({'code': 404, 'msg': '司机不存在'})
    data = request.get_json()
    if 'name' in data:
        driver.name = data['name']
    if 'phone' in data:
        driver.phone = data['phone']
    if 'status' in data:
        driver.status = data['status']
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': driver.to_dict()})


@app.route('/api/drivers/<int:driver_id>', methods=['DELETE'])
@login_required
def delete_driver(driver_id):
    driver = Driver.query.get(driver_id)
    if not driver:
        return jsonify({'code': 404, 'msg': '司机不存在'})
    db.session.delete(driver)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


@app.route('/api/drivers/settlement-stats')
@login_required
def driver_settlement_stats():
    """获取所有司机在当前结算周期内的费用统计"""
    settlement_start, settlement_end = get_settlement_range()
    start_dt = datetime.combine(settlement_start, datetime.min.time())
    end_dt = datetime.combine(settlement_end, datetime.max.time())

    drivers = Driver.query.filter(Driver.status != 'inactive').all()
    result = []
    for driver in drivers:
        tasks = Task.query.filter(
            Task.driver_id == driver.id,
            Task.status.in_(['completed', 'scheduled']),
            Task.departure_time >= start_dt,
            Task.departure_time <= end_dt
        ).all()
        total_actual = sum(t.actual_labor_fee for t in tasks if t.status == 'completed')
        total_estimated = sum(t.labor_fee for t in tasks if t.status == 'scheduled')
        task_details = [{
            'id': t.id,
            'departure': t.departure,
            'destination': t.destination,
            'departure_time': t.departure_time.strftime('%Y-%m-%d %H:%M') if t.departure_time else '',
            'client_name': t.client_name,
            'labor_fee': t.labor_fee,
            'actual_labor_fee': t.actual_labor_fee,
            'status': t.status
        } for t in sorted(tasks, key=lambda x: x.departure_time or datetime.min, reverse=True)]
        result.append({
            'driver_id': driver.id,
            'driver_name': driver.name,
            'driver_phone': driver.phone,
            'task_count': len(tasks),
            'total_actual_labor_fee': total_actual,
            'total_estimated_labor_fee': total_estimated,
            'total_fee': total_actual + total_estimated,
            'tasks': task_details
        })

    return jsonify({
        'code': 200,
        'data': {
            'drivers': result,
            'settlement_start': settlement_start.strftime('%m月%d日'),
            'settlement_end': settlement_end.strftime('%m月%d日')
        }
    })


@app.route('/api/drivers/<int:driver_id>/history')
@login_required
def driver_history(driver_id):
    """司机历史任务与结算费用查询
    settlement_month(YYYY-MM)：按结算月份筛选任务明细，周期为上月26日至本月25日
    """
    driver = Driver.query.get(driver_id)
    if not driver:
        return jsonify({'code': 404, 'msg': '司机不存在'})

    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    settlement_month = request.args.get('settlement_month', '').strip()

    # 全部有效任务（已完成 + 已排班），按出车时间倒序
    base_query = Task.query.filter(
        Task.driver_id == driver_id,
        Task.status.in_(['completed', 'scheduled'])
    )
    all_tasks = base_query.order_by(Task.departure_time.desc()).all()

    # 按结算周期分组汇总（全部周期概览）
    period_map = {}
    for t in all_tasks:
        _, _, label = get_period_bounds(t.departure_time)
        if label not in period_map:
            period_map[label] = {
                'period': label,
                'task_count': 0,
                'total_labor_fee': 0.0,
                'paid_labor_fee': 0.0,
                'unpaid_labor_fee': 0.0
            }
        p = period_map[label]
        p['task_count'] += 1
        fee = float(t.actual_labor_fee or 0) if t.status == 'completed' else float(t.labor_fee or 0)
        p['total_labor_fee'] += fee
        if t.is_paid:
            p['paid_labor_fee'] += fee
        else:
            p['unpaid_labor_fee'] += fee

    period_summary = sorted(period_map.values(), key=lambda x: x['period'], reverse=True)
    # 结算月份 = 周期结束日所在月（label 格式: "2026-07-26 ~ 2026-08-25" → "2026-08"）
    available_months = sorted({p['period'].split(' ~ ')[1][:7] for p in period_summary}, reverse=True)

    # 按结算月份筛选任务明细
    if settlement_month:
        try:
            ps, pe = settlement_range_for_month(settlement_month)
            start_dt = datetime.combine(ps, datetime.min.time())
            end_dt = datetime.combine(pe, datetime.max.time())
            filtered = [t for t in all_tasks if start_dt <= t.departure_time <= end_dt]
        except (ValueError, IndexError):
            filtered = all_tasks
            settlement_month = ''
    else:
        filtered = all_tasks

    # 当前筛选范围的汇总
    totals = {
        'task_count': len(filtered),
        'total_labor_fee': 0.0,
        'paid_labor_fee': 0.0,
        'unpaid_labor_fee': 0.0
    }
    for t in filtered:
        fee = float(t.actual_labor_fee or 0) if t.status == 'completed' else float(t.labor_fee or 0)
        totals['total_labor_fee'] += fee
        if t.is_paid:
            totals['paid_labor_fee'] += fee
        else:
            totals['unpaid_labor_fee'] += fee

    # 分页任务明细
    total = len(filtered)
    start_idx = (page - 1) * per_page
    paged_tasks = [t.to_dict() for t in filtered[start_idx:start_idx + per_page]]

    return jsonify({
        'code': 200,
        'data': {
            'driver': {'id': driver.id, 'name': driver.name, 'phone': driver.phone},
            'period_summary': period_summary,
            'available_months': available_months,
            'settlement_month': settlement_month,
            'totals': totals,
            'tasks': paged_tasks,
            'total': total,
            'page': page,
            'per_page': per_page
        }
    })


# ==================== Vehicles ====================

@app.route('/api/vehicles', methods=['GET'])
@login_required
def list_vehicles():
    vehicles = Vehicle.query.all()
    return jsonify({'code': 200, 'data': [v.to_dict() for v in vehicles]})


def get_settlement_range(today=None):
    """返回当前结算周期 (start_date, end_date)，每月26日至次月25日"""
    if today is None:
        today = date.today()
    if today.day >= 26:
        start = today.replace(day=26)
        if today.month == 12:
            end = today.replace(year=today.year + 1, month=1, day=25)
        else:
            end = today.replace(month=today.month + 1, day=25)
    else:
        if today.month == 1:
            start = today.replace(year=today.year - 1, month=12, day=26)
        else:
            start = today.replace(month=today.month - 1, day=26)
        end = today.replace(day=25)
    return start, end


def get_period_bounds(dt):
    """给定日期，返回其所属结算周期 (start_date, end_date, label)，每月26日至次月25日"""
    d = dt.date() if hasattr(dt, 'date') else dt
    if d.day >= 26:
        start = d.replace(day=26)
        if d.month == 12:
            end = d.replace(year=d.year + 1, month=1, day=25)
        else:
            end = d.replace(month=d.month + 1, day=25)
    else:
        if d.month == 1:
            start = d.replace(year=d.year - 1, month=12, day=26)
        else:
            start = d.replace(month=d.month - 1, day=26)
        end = d.replace(day=25)
    label = f"{start.isoformat()} ~ {end.isoformat()}"
    return start, end, label


def calc_plan_aggregates(plan):
    """从座位配置行计算汇总：(总租车费, 总司机差费, 外部车费)"""
    total_rental = 0.0
    total_labor = 0.0
    external_rental = 0.0
    for p in plan:
        c = int(p.get('count', 1) or 1)
        rf = float(p.get('rental_fee', 0) or 0)
        lf = float(p.get('labor_fee', 0) or 0)
        total_rental += rf * c
        if p.get('external'):
            external_rental += rf * c
        else:
            total_labor += lf * c
    return round(total_rental, 2), round(total_labor, 2), round(external_rental, 2)


def settlement_range_for_month(month_str):
    """按结算月份(YYYY-MM)返回结算周期 (start_date, end_date)
    结算月份指周期结束所在月：2026-08 → 2026-07-26 ~ 2026-08-25
    """
    year, month = int(month_str[:4]), int(month_str[5:7])
    end = date(year, month, 25)
    if month == 1:
        start = date(year - 1, 12, 26)
    else:
        start = date(year, month - 1, 26)
    return start, end


def _parse_date(val):
    """Convert empty/falsy string to None, pass through valid date strings."""
    if not val or not str(val).strip():
        return None
    return val

def _amap_geocode(address):
    """调用高德地理编码API，返回经纬度字符串 'lng,lat' 或 None"""
    try:
        params = urllib.parse.urlencode({
            'address': address,
            'key': app.config['AMAP_KEY'],
            'output': 'json'
        })
        url = f'https://restapi.amap.com/v3/geocode/geo?{params}'
        with urllib.request.urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read().decode())
            if data.get('status') == '1' and data.get('geocodes'):
                return data['geocodes'][0]['location']
    except Exception:
        pass
    return None

@app.route('/api/estimate-toll')
@login_required
def estimate_toll():
    """根据出发地和目的地，调用高德驾车路线规划获取过路费预估"""
    departure = request.args.get('departure', '').strip()
    destination = request.args.get('destination', '').strip()
    if not departure or not destination:
        return jsonify({'code': 400, 'msg': '出发地和目的地不能为空'})

    origin_loc = _amap_geocode(departure)
    dest_loc = _amap_geocode(destination)
    if not origin_loc or not dest_loc:
        return jsonify({'code': 400, 'msg': '地址解析失败，请检查输入'})

    try:
        params = urllib.parse.urlencode({
            'origin': origin_loc,
            'destination': dest_loc,
            'extensions': 'all',
            'strategy': 0,
            'key': app.config['AMAP_KEY']
        })
        url = f'https://restapi.amap.com/v3/direction/driving?{params}'
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            if data.get('status') == '1' and data.get('route', {}).get('paths'):
                path = data['route']['paths'][0]
                tolls = float(path.get('tolls', 0))
                distance = round(float(path.get('distance', 0)) / 1000, 1)
                duration = round(float(path.get('duration', 0)) / 60)
                return jsonify({'code': 200, 'data': {
                    'tolls': tolls,
                    'distance': distance,
                    'duration': duration
                }})
    except Exception:
        pass
    return jsonify({'code': 500, 'msg': '路线查询失败'})

@app.route('/api/system-config/<key>')
@login_required
def get_system_config(key):
    value = SystemConfig.get(key)
    return jsonify({'code': 200, 'data': value})

@app.route('/api/system-config/<key>', methods=['PUT'])
@admin_required
def update_system_config(key):
    data = request.get_json()
    value = data.get('value', '')
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    SystemConfig.set(key, value)
    return jsonify({'code': 200, 'msg': '保存成功'})

@app.route('/api/vehicles', methods=['POST'])
@login_required
def create_vehicle():
    data = request.get_json()
    vehicle = Vehicle(
        plate_number=data.get('plate_number', ''),
        capacity=data.get('capacity', ''),
        vehicle_type=data.get('vehicle_type', ''),
        company=data.get('company', ''),
        status=data.get('status', 'available'),
        registration_date=_parse_date(data.get('registration_date', '')),
        issue_date=_parse_date(data.get('issue_date', '')),
        usage_type=data.get('usage_type', ''),
        brand_model=data.get('brand_model', ''),
        inspection_expiry=_parse_date(data.get('inspection_expiry', '')),
        scrap_date=data.get('scrap_date', ''),
        insurance_expiry=_parse_date(data.get('insurance_expiry', ''))
    )
    db.session.add(vehicle)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': vehicle.to_dict()})


@app.route('/api/vehicles/<int:vehicle_id>', methods=['PUT'])
@login_required
def update_vehicle(vehicle_id):
    vehicle = Vehicle.query.get(vehicle_id)
    if not vehicle:
        return jsonify({'code': 404, 'msg': '车辆不存在'})
    data = request.get_json()
    if 'plate_number' in data:
        vehicle.plate_number = data['plate_number']
    if 'capacity' in data:
        vehicle.capacity = data['capacity']
    if 'vehicle_type' in data:
        vehicle.vehicle_type = data['vehicle_type']
    if 'company' in data:
        vehicle.company = data['company']
    if 'status' in data:
        vehicle.status = data['status']
    if 'mileage' in data:
        vehicle.mileage = data['mileage']
    for field in ['registration_date', 'issue_date', 'usage_type', 'brand_model', 'inspection_expiry', 'scrap_date', 'insurance_expiry']:
        if field in data:
            if field in ('registration_date', 'issue_date', 'inspection_expiry', 'insurance_expiry'):
                setattr(vehicle, field, _parse_date(data[field]))
            else:
                setattr(vehicle, field, data[field])
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': vehicle.to_dict()})


@app.route('/api/vehicles/<int:vehicle_id>', methods=['DELETE'])
@login_required
def delete_vehicle(vehicle_id):
    vehicle = Vehicle.query.get(vehicle_id)
    if not vehicle:
        return jsonify({'code': 404, 'msg': '车辆不存在'})
    db.session.delete(vehicle)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Vehicle Companies ====================

@app.route('/api/vehicle-companies', methods=['GET'])
@login_required
def list_vehicle_companies():
    companies = VehicleCompany.query.order_by(VehicleCompany.id).all()
    return jsonify({'code': 200, 'data': [c.to_dict() for c in companies]})


@app.route('/api/vehicle-companies', methods=['POST'])
@login_required
def create_vehicle_company():
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'code': 400, 'msg': '请输入单位名称'})
    if VehicleCompany.query.filter_by(name=name).first():
        return jsonify({'code': 400, 'msg': '单位名称已存在'})
    company = VehicleCompany(
        name=name,
        contact_person=data.get('contact_person', ''),
        phone=data.get('phone', ''),
        address=data.get('address', '')
    )
    db.session.add(company)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': company.to_dict()})


@app.route('/api/vehicle-companies/<int:company_id>', methods=['PUT'])
@login_required
def update_vehicle_company(company_id):
    company = VehicleCompany.query.get(company_id)
    if not company:
        return jsonify({'code': 404, 'msg': '单位不存在'})
    data = request.get_json()
    old_name = company.name
    company.name = data.get('name', company.name).strip()
    company.contact_person = data.get('contact_person', company.contact_person)
    company.phone = data.get('phone', company.phone)
    company.address = data.get('address', company.address)
    # 同步更新车辆表中的公司名
    if old_name != company.name:
        Vehicle.query.filter_by(company=old_name).update({'company': company.name})
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': company.to_dict()})


@app.route('/api/vehicle-companies/<int:company_id>', methods=['DELETE'])
@login_required
def delete_vehicle_company(company_id):
    company = VehicleCompany.query.get(company_id)
    if not company:
        return jsonify({'code': 404, 'msg': '单位不存在'})
    db.session.delete(company)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Long Rental Contracts ====================

def generate_contract_no():
    """生成合同编号 CZHT-YYYYMMDD-NNN"""
    today = datetime.now().strftime('%Y%m%d')
    prefix = f'CZHT-{today}-'
    last = LongRentalContract.query.filter(
        LongRentalContract.contract_no.like(f'{prefix}%')
    ).order_by(LongRentalContract.id.desc()).first()
    if last:
        seq = int(last.contract_no.split('-')[-1]) + 1
    else:
        seq = 1
    return f'{prefix}{seq:03d}'


@app.route('/api/long-rental-contracts', methods=['GET'])
@login_required
def list_long_rental_contracts():
    status = request.args.get('status', '')
    q = LongRentalContract.query
    if status:
        q = q.filter_by(status=status)
    contracts = q.order_by(LongRentalContract.id.desc()).all()
    result = []
    for c in contracts:
        d = c.to_dict()
        paid_total = sum(b.total_amount for b in c.bills if b.is_paid)
        unpaid_total = sum(b.total_amount for b in c.bills if not b.is_paid)
        d['paid_total'] = paid_total
        d['unpaid_total'] = unpaid_total
        d['bill_count'] = len(c.bills)
        result.append(d)
    return jsonify({'code': 200, 'data': result})


@app.route('/api/long-rental-contracts', methods=['POST'])
@login_required
def create_long_rental_contract():
    data = request.get_json()
    client_id = data.get('client_id')
    client = Client.query.get(client_id) if client_id else None
    contract = LongRentalContract(
        contract_no=generate_contract_no(),
        client_id=client_id,
        client_name=client.name if client else data.get('client_name', ''),
        vehicle_id=data.get('vehicle_id'),
        driver_id=data.get('driver_id'),
        start_date=datetime.strptime(data['start_date'], '%Y-%m-%d').date() if data.get('start_date') else datetime.now().date(),
        end_date=datetime.strptime(data['end_date'], '%Y-%m-%d').date() if data.get('end_date') else None,
        monthly_rental_fee=data.get('monthly_rental_fee', 0),
        remark=data.get('remark', ''),
        status='active'
    )
    db.session.add(contract)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': contract.to_dict()})


@app.route('/api/long-rental-contracts/<int:contract_id>', methods=['PUT'])
@login_required
def update_long_rental_contract(contract_id):
    contract = LongRentalContract.query.get(contract_id)
    if not contract:
        return jsonify({'code': 404, 'msg': '合同不存在'})
    data = request.get_json()
    if 'client_id' in data:
        client = Client.query.get(data['client_id'])
        contract.client_id = data['client_id']
        contract.client_name = client.name if client else ''
    if 'vehicle_id' in data:
        contract.vehicle_id = data['vehicle_id']
    if 'driver_id' in data:
        contract.driver_id = data['driver_id']
    if 'start_date' in data and data['start_date']:
        contract.start_date = datetime.strptime(data['start_date'], '%Y-%m-%d').date()
    if 'end_date' in data:
        contract.end_date = datetime.strptime(data['end_date'], '%Y-%m-%d').date() if data['end_date'] else None
    if 'monthly_rental_fee' in data:
        contract.monthly_rental_fee = data['monthly_rental_fee']
    if 'remark' in data:
        contract.remark = data['remark']
    if 'status' in data:
        contract.status = data['status']
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': contract.to_dict()})


@app.route('/api/long-rental-contracts/<int:contract_id>', methods=['DELETE'])
@login_required
def delete_long_rental_contract(contract_id):
    contract = LongRentalContract.query.get(contract_id)
    if not contract:
        return jsonify({'code': 404, 'msg': '合同不存在'})
    LongRentalBill.query.filter_by(contract_id=contract_id).delete()
    db.session.delete(contract)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Long Rental Bills ====================

@app.route('/api/long-rental-contracts/<int:contract_id>/bills', methods=['GET'])
@login_required
def list_long_rental_bills(contract_id):
    contract = LongRentalContract.query.get(contract_id)
    if not contract:
        return jsonify({'code': 404, 'msg': '合同不存在'})
    bills = LongRentalBill.query.filter_by(contract_id=contract_id).order_by(LongRentalBill.bill_month.desc()).all()
    return jsonify({'code': 200, 'data': [b.to_dict() for b in bills]})


@app.route('/api/long-rental-contracts/<int:contract_id>/bills', methods=['POST'])
@login_required
def create_long_rental_bill(contract_id):
    contract = LongRentalContract.query.get(contract_id)
    if not contract:
        return jsonify({'code': 404, 'msg': '合同不存在'})
    data = request.get_json()
    bill_month = data.get('bill_month', '')
    if not bill_month:
        return jsonify({'code': 400, 'msg': '请选择账单月份'})
    existing = LongRentalBill.query.filter_by(contract_id=contract_id, bill_month=bill_month).first()
    if existing:
        return jsonify({'code': 400, 'msg': f'{bill_month} 月份账单已存在'})
    rental_fee = data.get('rental_fee', contract.monthly_rental_fee)
    fuel_fee = data.get('fuel_fee', 0)
    bridge_fee = data.get('bridge_fee', 0)
    other_fee = data.get('other_fee', 0)
    bill = LongRentalBill(
        contract_id=contract_id,
        bill_month=bill_month,
        rental_fee=rental_fee,
        fuel_fee=fuel_fee,
        bridge_fee=bridge_fee,
        other_fee=other_fee,
        total_amount=rental_fee + fuel_fee + bridge_fee + other_fee,
        is_paid=data.get('is_paid', False),
        paid_date=datetime.strptime(data['paid_date'], '%Y-%m-%d').date() if data.get('paid_date') else None,
        paid_method=data.get('paid_method', ''),
        remark=data.get('remark', '')
    )
    db.session.add(bill)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': bill.to_dict()})


@app.route('/api/long-rental-bills/<int:bill_id>', methods=['PUT'])
@login_required
def update_long_rental_bill(bill_id):
    bill = LongRentalBill.query.get(bill_id)
    if not bill:
        return jsonify({'code': 404, 'msg': '账单不存在'})
    data = request.get_json()
    for field in ['rental_fee', 'fuel_fee', 'bridge_fee', 'other_fee']:
        if field in data:
            setattr(bill, field, data[field])
    bill.total_amount = bill.rental_fee + bill.fuel_fee + bill.bridge_fee + bill.other_fee
    if 'is_paid' in data:
        bill.is_paid = data['is_paid']
    if 'paid_date' in data:
        bill.paid_date = datetime.strptime(data['paid_date'], '%Y-%m-%d').date() if data['paid_date'] else None
    if 'paid_method' in data:
        bill.paid_method = data['paid_method']
    if 'remark' in data:
        bill.remark = data['remark']
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': bill.to_dict()})


@app.route('/api/long-rental-bills/<int:bill_id>', methods=['DELETE'])
@login_required
def delete_long_rental_bill(bill_id):
    bill = LongRentalBill.query.get(bill_id)
    if not bill:
        return jsonify({'code': 404, 'msg': '账单不存在'})
    db.session.delete(bill)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Location Labor Rates ====================

@app.route('/api/labor-rates', methods=['GET'])
@login_required
def list_labor_rates():
    rates = LocationLaborRate.query.all()
    return jsonify({'code': 200, 'data': [r.to_dict() for r in rates]})


@app.route('/api/labor-rates', methods=['POST'])
@login_required
def create_labor_rate():
    data = request.get_json()
    rate = LocationLaborRate(
        location=data.get('location', ''),
        labor_rate=data.get('labor_rate', 0),
        days=data.get('days', 1)
    )
    db.session.add(rate)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': rate.to_dict()})


@app.route('/api/labor-rates/<int:rate_id>', methods=['DELETE'])
@login_required
def delete_labor_rate(rate_id):
    rate = LocationLaborRate.query.get(rate_id)
    if not rate:
        return jsonify({'code': 404, 'msg': '记录不存在'})
    db.session.delete(rate)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Clients ====================

@app.route('/api/clients', methods=['GET'])
@login_required
def list_clients():
    clients = Client.query.order_by(Client.created_at.desc()).all()
    return jsonify({'code': 200, 'data': [c.to_dict(include_contacts=True) for c in clients]})


@app.route('/api/clients', methods=['POST'])
@login_required
def create_client():
    data = request.get_json()
    client = Client(name=data.get('name', ''), address=data.get('address', ''))
    db.session.add(client)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '创建成功', 'data': client.to_dict(include_contacts=True)})


@app.route('/api/clients/<int:client_id>', methods=['GET'])
@login_required
def get_client(client_id):
    client = Client.query.get(client_id)
    if not client:
        return jsonify({'code': 404, 'msg': '单位不存在'})
    return jsonify({'code': 200, 'data': client.to_dict(include_contacts=True)})


@app.route('/api/clients/<int:client_id>', methods=['PUT'])
@login_required
def update_client(client_id):
    client = Client.query.get(client_id)
    if not client:
        return jsonify({'code': 404, 'msg': '单位不存在'})
    data = request.get_json()
    client.name = data.get('name', client.name)
    client.address = data.get('address', client.address)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': client.to_dict(include_contacts=True)})


@app.route('/api/clients/<int:client_id>', methods=['DELETE'])
@login_required
def delete_client(client_id):
    client = Client.query.get(client_id)
    if not client:
        return jsonify({'code': 404, 'msg': '单位不存在'})
    db.session.delete(client)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


@app.route('/api/clients/<int:client_id>/contacts', methods=['POST'])
@login_required
def add_contact(client_id):
    client = Client.query.get(client_id)
    if not client:
        return jsonify({'code': 404, 'msg': '单位不存在'})
    data = request.get_json()
    contact = ClientContact(
        client_id=client_id,
        name=data.get('name', ''),
        phone=data.get('phone', ''),
        wx_userid=data.get('wx_userid', ''),
        wx_sender=data.get('wx_sender', ''),
        external_corp_name=data.get('external_corp_name', '')
    )
    db.session.add(contact)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '添加成功', 'data': contact.to_dict()})


@app.route('/api/clients/<int:client_id>/contacts/<int:contact_id>', methods=['PUT'])
@login_required
def update_contact(client_id, contact_id):
    contact = ClientContact.query.filter_by(id=contact_id, client_id=client_id).first()
    if not contact:
        return jsonify({'code': 404, 'msg': '联系人不存在'})
    data = request.get_json()
    if 'name' in data:
        contact.name = data['name']
    if 'phone' in data:
        contact.phone = data['phone']
    if 'wx_userid' in data:
        contact.wx_userid = data['wx_userid']
    if 'wx_sender' in data:
        contact.wx_sender = data['wx_sender']
    if 'external_corp_name' in data:
        contact.external_corp_name = data['external_corp_name']
    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': contact.to_dict()})


@app.route('/api/clients/<int:client_id>/contacts/<int:contact_id>', methods=['DELETE'])
@login_required
def delete_contact(client_id, contact_id):
    contact = ClientContact.query.filter_by(id=contact_id, client_id=client_id).first()
    if not contact:
        return jsonify({'code': 404, 'msg': '联系人不存在'})
    db.session.delete(contact)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Tasks ====================

@app.route('/api/tasks', methods=['GET'])
@login_required
def list_tasks():
    status = request.args.get('status', '')
    limit = request.args.get('limit', 0, type=int)

    query = Task.query.options(
        selectinload(Task.task_vehicles).selectinload(TaskVehicle.vehicle),
        selectinload(Task.task_vehicles).selectinload(TaskVehicle.driver),
        selectinload(Task.vehicle),
        selectinload(Task.driver),
        selectinload(Task.client),
        selectinload(Task.contact),
    )
    if status == 'active':
        query = query.filter(Task.status.in_(['pending', 'scheduled']))
    elif status and status != 'all':
        query = query.filter(Task.status == status)

    query = query.order_by(Task.departure_time.desc(), Task.created_at.desc())
    if limit > 0:
        query = query.limit(limit)
    tasks = query.all()
    return jsonify({'code': 200, 'data': [t.to_dict() for t in tasks]})


@app.route('/api/tasks/filtered', methods=['GET'])
@login_required
def list_filtered_tasks():
    status = request.args.get('status', '')
    client = request.args.get('client', '')
    company = request.args.get('company', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')

    query = Task.query.options(
        selectinload(Task.task_vehicles).selectinload(TaskVehicle.vehicle),
        selectinload(Task.task_vehicles).selectinload(TaskVehicle.driver),
        selectinload(Task.vehicle),
        selectinload(Task.driver),
        selectinload(Task.client),
        selectinload(Task.contact),
    )
    if status and status != 'all':
        query = query.filter(Task.status == status)
    if client:
        query = query.filter(db.or_(
            Task.client_name.like(f'%{client}%'),
            Task.client.has(Client.name.like(f'%{client}%'))
        ))
    if company:
        companies = [c for c in company.split(',') if c]
        query = query.join(Vehicle, Task.vehicle_id == Vehicle.id).filter(Vehicle.company.in_(companies))
    if start_date:
        query = query.filter(Task.departure_time >= start_date)
    if end_date:
        query = query.filter(Task.departure_time <= end_date + ' 23:59:59')

    tasks = query.order_by(Task.departure_time.desc(), Task.created_at.desc()).limit(1000).all()
    return jsonify({'code': 200, 'data': [t.to_dict() for t in tasks]})


@app.route('/api/tasks/<int:task_id>/change-log', methods=['GET'])
@login_required
def get_task_change_log(task_id):
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'}), 404
    return jsonify({'code': 200, 'data': task.get_change_log()})


def calc_rental_days(departure_time, return_time):
    """根据出车时间和回程时间自动计算租用天数：≤5小时=半天，>5小时按整数天"""
    if not return_time or not departure_time:
        return 1
    if return_time <= departure_time:
        return 0.5
    diff_hours = (return_time - departure_time).total_seconds() / 3600
    if diff_hours <= 5:
        return 0.5
    import math
    return math.ceil(diff_hours / 24)


@app.route('/api/tasks', methods=['POST'])
@login_required
def create_task():
    data = request.get_json()
    departure_time = datetime.strptime(data['departure_time'], '%Y-%m-%d %H:%M')
    return_time = datetime.strptime(data['return_time'], '%Y-%m-%d %H:%M') if data.get('return_time') else None
    rental_days = calc_rental_days(departure_time, return_time) if return_time else None
    client_type = data.get('client_type', 'personal')
    client_name = data.get('client_name', '')
    client_phone = data.get('client_phone', '')
    client_id = data.get('client_id')
    contact_id = data.get('contact_id')
    # 单位模式：从联系人填充姓名和电话
    if client_type == 'company' and contact_id:
        contact = ClientContact.query.get(contact_id)
        if contact:
            client_name = contact.name
            client_phone = contact.phone
            client_id = contact.client_id

    # 座位数配置：多车不同座位数
    capacity_plan = data.get('capacity_plan', [])
    vehicle_count = data.get('vehicle_count', 1)
    vehicle_type = data.get('vehicle_type', '')
    capacity_plan_json = ''
    plan_rental, plan_labor, plan_external = 0, 0, 0
    if capacity_plan:
        # 过滤无效行
        capacity_plan = [p for p in capacity_plan if p.get('vehicle_type') and int(p.get('count', 0) or 0) > 0]
        if capacity_plan:
            vehicle_count = sum(int(p['count']) for p in capacity_plan)
            vehicle_type = '、'.join(f"{p['vehicle_type']}×{p['count']}" for p in capacity_plan)
            capacity_plan_json = json.dumps(capacity_plan, ensure_ascii=False)
            plan_rental, plan_labor, plan_external = calc_plan_aggregates(capacity_plan)

    task = Task(
        client_type=client_type,
        client_name=client_name,
        client_phone=client_phone,
        client_id=client_id,
        contact_id=contact_id,
        departure=data.get('departure', ''),
        destination=data.get('destination', ''),
        departure_time=departure_time,
        return_time=return_time,
        rental_days=rental_days,
        vehicle_type=vehicle_type,
        vehicle_count=vehicle_count,
        capacity_plan=capacity_plan_json,
        self_drive=data.get('self_drive', False),
        external_vehicle=data.get('external_vehicle', False),
        rental_bill_mode=data.get('rental_bill_mode', 'fixed'),
        rental_daily_rate=data.get('rental_daily_rate', 0),
        mileage=data.get('mileage', 0),
        rental_fee=plan_rental if plan_rental else data.get('rental_fee', 0),
        fuel_fee=data.get('fuel_fee', 0),
        bridge_fee=data.get('bridge_fee', 0),
        labor_fee=plan_labor if plan_labor else data.get('labor_fee', 0),
        external_rental=plan_external,
        remark=data.get('remark', ''),
        status='pending'
    )
    # 按天计费：租车费 = 单价 × 天数（天数未知时为0，完成补录后重算）
    if task.rental_bill_mode == 'daily':
        task.rental_fee = round((task.rental_daily_rate or 0) * (rental_days or 0), 2) if return_time else 0
    # 按里程计费：租车费待定，完成填起止里程后计算
    if task.rental_bill_mode == 'mileage':
        task.rental_fee = 0
    if task.external_vehicle:
        # 全部外部车辆：费用归零，利润按租车费10%提成
        task.mileage = 0
        task.fuel_fee = 0
        task.bridge_fee = 0
        task.labor_fee = 0
        task.external_rental = task.rental_fee
        task.estimated_cost = round((task.rental_fee or 0) * 0.9, 2)
        task.estimated_profit = round((task.rental_fee or 0) * 0.1, 2)
    else:
        # 内部/混合：内部车费-成本 + 外部车费10%提成
        task.estimated_cost = (task.fuel_fee or 0) + (task.bridge_fee or 0) + (task.labor_fee or 0)
        internal_rental = (task.rental_fee or 0) - (task.external_rental or 0)
        task.estimated_profit = round(internal_rental + (task.external_rental or 0) * 0.1 - task.estimated_cost, 2)
    db.session.add(task)
    db.session.flush()
    # 自动生成任务编号：TASK-YYYYMMDD-ID
    task.task_no = f'TASK-{task.created_at.strftime("%Y%m%d")}-{task.id}'
    
    # 创建车辆分配记录
    for _ in range(task.vehicle_count):
        tv = TaskVehicle(task_id=task.id, status='pending')
        db.session.add(tv)
    
    db.session.commit()
    db.session.commit()
    return jsonify({'code': 200, 'msg': '任务创建成功', 'data': task.to_dict()})


@app.route('/api/tasks/import', methods=['POST'])
@permission_required('task')
def import_tasks():
    data = request.get_json()
    rows = data.get('rows', [])
    if not rows:
        return jsonify({'code': 400, 'msg': '没有导入数据'})

    INTERNAL_COMPANIES = ['大众司', '国开司', '国顺司']
    created = []
    errors = []
    new_clients = []

    for idx, row in enumerate(rows):
        try:
            client_name = (row.get('client_name') or '').strip()
            if not client_name:
                errors.append({'row': idx + 1, 'msg': '用车方为空'})
                continue

            # 解析时间
            departure_time = None
            return_time = None
            if not row.get('departure_time'):
                errors.append({'row': idx + 1, 'msg': '出车时间为空，已跳过'})
                continue
            if row.get('departure_time'):
                try:
                    departure_time = datetime.strptime(row['departure_time'].strip(), '%Y-%m-%d %H:%M')
                except ValueError:
                    try:
                        departure_time = datetime.strptime(row['departure_time'].strip(), '%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        pass
            if row.get('return_time'):
                try:
                    return_time = datetime.strptime(row['return_time'].strip(), '%Y-%m-%d %H:%M')
                except ValueError:
                    try:
                        return_time = datetime.strptime(row['return_time'].strip(), '%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        pass

            rental_days = float(row.get('rental_days') or 1)
            rental_fee = float(row.get('rental_fee') or 0)
            mileage = float(row.get('mileage') or 0)
            start_mileage = float(row.get('start_mileage') or 0)
            end_mileage = float(row.get('end_mileage') or 0)
            self_drive = bool(row.get('self_drive'))
            external_vehicle = bool(row.get('external_vehicle'))
            vehicle_type = row.get('vehicle_type') or ''
            plate_number = (row.get('plate_number') or '').strip()
            driver_name = (row.get('driver_name') or '').strip()
            company = (row.get('company') or '').strip()
            paid_method = (row.get('paid_method') or '').strip()
            is_paid = bool(row.get('is_paid'))
            invoice_remark = (row.get('invoice_remark') or '').strip()
            contract_no = (row.get('contract_no') or '').strip()
            remark = (row.get('remark') or '').strip()

            # 车辆匹配或自动创建
            vehicle_id = None
            if plate_number:
                v = Vehicle.query.filter_by(plate_number=plate_number).first()
                if not v:
                    v = Vehicle(plate_number=plate_number, company=company or '', vehicle_type=vehicle_type or '', capacity=vehicle_type or '', status='active')
                    db.session.add(v)
                    db.session.flush()
                vehicle_id = v.id
                if company and not v.company:
                    v.company = company

            # 司机匹配或自动创建
            driver_id = None
            if driver_name and driver_name != '自驾':
                d = Driver.query.filter_by(name=driver_name).first()
                if not d:
                    d = Driver(name=driver_name, phone='', status='active')
                    db.session.add(d)
                    db.session.flush()
                driver_id = d.id

            # 状态推断
            if start_mileage or end_mileage:
                status = 'completed'
            elif plate_number:
                status = 'scheduled'
            else:
                status = 'pending'

            # 费用
            external_rental = rental_fee if external_vehicle else 0
            estimated_cost = rental_fee if external_vehicle else rental_fee
            estimated_profit = 0 if external_vehicle else rental_fee
            if external_vehicle:
                if self_drive:
                    commission = 50 * rental_days
                    estimated_profit = round(commission, 2)
                    estimated_cost = round(rental_fee - commission, 2)
                else:
                    estimated_cost = round(rental_fee * 0.9, 2)
                    estimated_profit = round(rental_fee * 0.1, 2)

            # 用车方解析：单位关联 clients（或按需新建），个人保持 personal
            row_client_type = (row.get('client_type') or '').strip()
            client = None
            row_client_id = row.get('client_id')
            if row_client_id:
                try:
                    client = Client.query.get(int(row_client_id))
                except (TypeError, ValueError):
                    client = None
            if not client:
                client = Client.query.filter_by(name=client_name).first()

            is_company = row_client_type == 'company' or (not row_client_type and client is not None)
            if is_company:
                if not client:
                    if row.get('create_client'):
                        client = Client(name=client_name, address='')
                        db.session.add(client)
                        db.session.flush()
                        new_clients.append({'id': client.id, 'name': client.name})
                    else:
                        errors.append({'row': idx + 1, 'msg': '用车单位不存在，请重新选择或新增'})
                        continue
                task_client_type = 'company'
                task_client_id = client.id
                task_client_name = ''
                task_client_phone = ''
            else:
                task_client_type = 'personal'
                task_client_id = None
                task_client_name = client_name
                task_client_phone = ''

            task = Task(
                client_type=task_client_type,
                client_name=task_client_name,
                client_phone=task_client_phone,
                client_id=task_client_id,
                contact_id=None,
                departure=row.get('departure') or '',
                destination='' if self_drive else (row.get('destination') or ''),
                vehicle_id=vehicle_id,
                driver_id=driver_id,
                vehicle_count=1,
                self_drive=self_drive,
                external_vehicle=external_vehicle,
                vehicle_type=vehicle_type,
                departure_time=departure_time,
                return_time=return_time,
                rental_days=rental_days,
                mileage=mileage,
                rental_fee=rental_fee,
                fuel_fee=0,
                bridge_fee=0,
                labor_fee=0,
                estimated_cost=estimated_cost,
                estimated_profit=estimated_profit,
                external_rental=external_rental,
                start_mileage=start_mileage,
                end_mileage=end_mileage,
                is_paid=is_paid,
                paid_method=paid_method,
                invoice_remark=invoice_remark,
                contract_no=contract_no,
                remark=remark,
                status=status
            )
            db.session.add(task)
            db.session.flush()
            task.task_no = f'TASK-{task.created_at.strftime("%Y%m%d")}-{task.id}'

            # 车辆分配记录
            if vehicle_id:
                tv = TaskVehicle(task_id=task.id, vehicle_id=vehicle_id, driver_id=driver_id,
                                 status='scheduled' if status != 'pending' else 'pending')
                db.session.add(tv)

            created.append({'row': idx + 1, 'task_no': task.task_no, 'client_name': client_name})
        except Exception as e:
            db.session.rollback()
            errors.append({'row': idx + 1, 'msg': str(e)[:200]})

    db.session.commit()
    return jsonify({'code': 200, 'data': {'created': len(created), 'errors': errors, 'tasks': created, 'new_clients': new_clients}})


@app.route('/api/tasks/<int:task_id>', methods=['PUT'])
@permission_required('task', 'report_edit')
def update_task(task_id):
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})
    data = request.get_json()

    # 已完成任务修改必须填写修改说明
    edit_reason = (data.get('edit_reason') or '').strip()
    if task.status == 'completed':
        if not edit_reason:
            return jsonify({'code': 400, 'msg': '请填写修改说明'})
        task.edit_reason = edit_reason

    # Handle client type change
    if 'client_type' in data:
        client_type = data.get('client_type', 'personal')
        task.client_type = client_type
        if client_type == 'company' and data.get('contact_id'):
            contact = ClientContact.query.get(data['contact_id'])
            if contact:
                task.client_name = contact.name
                task.client_phone = contact.phone
                task.client_id = contact.client_id
                task.contact_id = contact.id
        else:
            task.client_name = data.get('client_name', task.client_name)
            task.client_phone = data.get('client_phone', task.client_phone)
            task.client_id = None
            task.contact_id = None

    # Record changes
    change_fields = {
        'client_name': '用车联系人',
        'client_phone': '联系电话',
        'departure': '出发地点',
        'destination': '目的地',
        'departure_time': '出车时间',
        'return_time': '回程时间',
        'vehicle_type': '车辆类型',
        'mileage': '任务里程',
        'rental_fee': '租车费',
        'fuel_fee': '油电费',
        'bridge_fee': '桥路费',
        'labor_fee': '司机人工费',
        'start_mileage': '起始里程',
        'end_mileage': '结束里程'
    }

    # Take snapshot before applying changes
    change_list = []
    for field, label in change_fields.items():
        if field in data:
            old_val = getattr(task, field)
            new_val = data[field]
            # Normalize comparison
            if field in ('mileage', 'rental_fee', 'fuel_fee', 'bridge_fee', 'labor_fee', 'start_mileage', 'end_mileage'):
                changed = float(old_val or 0) != float(new_val or 0)
            elif field in ('departure_time', 'return_time'):
                old_str = old_val.strftime('%Y-%m-%d %H:%M') if old_val else ''
                changed = old_str != str(new_val)
            else:
                changed = str(old_val) != str(new_val)
            if changed:
                change_list.append({'field': label, 'old_value': str(old_val or ''), 'new_value': str(new_val)})
                if field in ('departure_time', 'return_time'):
                    new_val = datetime.strptime(new_val, '%Y-%m-%d %H:%M') if new_val else None
                setattr(task, field, new_val)

    # Recalculate rental_days if departure_time or return_time changed
    if 'departure_time' in data or 'return_time' in data:
        task.rental_days = calc_rental_days(task.departure_time, task.return_time)

    # 租车费计费模式
    if 'rental_bill_mode' in data:
        task.rental_bill_mode = data.get('rental_bill_mode') or 'fixed'
    if 'rental_daily_rate' in data:
        task.rental_daily_rate = data.get('rental_daily_rate') or 0
    if task.rental_bill_mode == 'daily' and any(f in data for f in ('rental_daily_rate', 'rental_bill_mode', 'departure_time', 'return_time')):
        if task.return_time:
            task.rental_fee = round((task.rental_daily_rate or 0) * (task.rental_days or 0), 2)

    # 外部车辆标记变更
    if 'external_vehicle' in data:
        task.external_vehicle = bool(data.get('external_vehicle'))
        if task.external_vehicle:
            task.mileage = 0
            task.fuel_fee = 0
            task.bridge_fee = 0
            task.labor_fee = 0

    # 重算预计成本和预估利润（费用字段可能被修改）
    if any(f in data for f in ('rental_fee', 'fuel_fee', 'bridge_fee', 'labor_fee', 'external_vehicle', 'capacity_plan')):
        if task.external_vehicle:
            if task.self_drive:
                _commission = 50 * (task.rental_days or 1)
                task.estimated_profit = round(_commission, 2)
                task.estimated_cost = round((task.rental_fee or 0) - _commission, 2)
            else:
                task.estimated_cost = round((task.rental_fee or 0) * 0.9, 2)
                task.estimated_profit = round((task.rental_fee or 0) * 0.1, 2)
        else:
            task.estimated_cost = (task.fuel_fee or 0) + (task.bridge_fee or 0) + (task.labor_fee or 0)
            internal_rental = (task.rental_fee or 0) - (task.external_rental or 0)
            task.estimated_profit = round(internal_rental + (task.external_rental or 0) * 0.1 - task.estimated_cost, 2)

    if change_list:
        # Take snapshot AFTER applying changes
        snapshot = {
            'client_name': task.client_name,
            'client_phone': task.client_phone,
            'departure': task.departure,
            'destination': task.destination,
            'departure_time': task.departure_time.strftime('%Y-%m-%d %H:%M') if task.departure_time else '',
            'return_time': task.return_time.strftime('%Y-%m-%d %H:%M') if task.return_time else '',
            'rental_days': task.rental_days,
            'vehicle_type': task.vehicle_type,
            'mileage': task.mileage,
            'rental_fee': task.rental_fee,
            'fuel_fee': task.fuel_fee,
            'bridge_fee': task.bridge_fee,
            'labor_fee': task.labor_fee,
        }
        task.add_changes(change_list, snapshot)

    # 修改说明记入变更记录
    if edit_reason:
        task.add_changes(
            [{'field': '修改说明', 'old_value': '', 'new_value': edit_reason}],
            {'edit_reason': edit_reason}
        )

    # 座位数配置更新
    if 'capacity_plan' in data:
        capacity_plan = data.get('capacity_plan', [])
        capacity_plan = [p for p in capacity_plan if p.get('vehicle_type') and int(p.get('count', 0) or 0) > 0]
        if capacity_plan:
            task.capacity_plan = json.dumps(capacity_plan, ensure_ascii=False)
            task.vehicle_count = sum(int(p['count']) for p in capacity_plan)
            task.vehicle_type = '、'.join(f"{p['vehicle_type']}×{p['count']}" for p in capacity_plan)
            # 汇总行级费用
            plan_rental, plan_labor, plan_external = calc_plan_aggregates(capacity_plan)
            if plan_rental or plan_labor or plan_external:
                task.rental_fee = plan_rental
                task.labor_fee = plan_labor
                task.external_rental = plan_external

    if 'remark' in data:
        task.remark = data['remark']

    # 如果修改了结束里程，同步更新车辆里程（取较大值）
    if 'end_mileage' in data and task.vehicle_id:
        new_end = float(data['end_mileage'] or 0)
        if new_end > 0:
            vehicle = Vehicle.query.get(task.vehicle_id)
            if vehicle and new_end > (vehicle.mileage or 0):
                vehicle.mileage = new_end

    db.session.commit()
    return jsonify({'code': 200, 'msg': '更新成功', 'data': task.to_dict()})


@app.route('/api/tasks/<int:task_id>', methods=['DELETE'])
@login_required
def delete_task(task_id):
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})
    # 先删除关联的确认记录和快照
    confirmations = ScheduleConfirmation.query.filter_by(task_id=task_id).all()
    for conf in confirmations:
        ConfirmationSnapshot.query.filter_by(confirmation_id=conf.id).delete()
    ScheduleConfirmation.query.filter_by(task_id=task_id).delete()
    db.session.delete(task)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Scheduling ====================

@app.route('/api/tasks/<int:task_id>/available-resources', methods=['GET'])
@login_required
def get_available_resources(task_id):
    """Get available vehicles and drivers for scheduling a task."""
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})

    task_start = task.departure_time
    task_end = task.return_time if task.return_time else task_start + timedelta(days=task.rental_days or 1)

    # Find vehicles that are busy during this time period
    busy_vehicle_ids = set()
    busy_driver_ids = set()

    scheduled_tasks = Task.query.filter(
        Task.status.in_(['scheduled', 'pending']),
        Task.id != task_id,
        Task.vehicle_id.isnot(None)
    ).all()

    for st in scheduled_tasks:
        st_start = st.departure_time
        st_end = st_start + timedelta(days=st.rental_days)
        # Check overlap
        if task_start < st_end and task_end > st_start:
            if st.vehicle_id:
                busy_vehicle_ids.add(st.vehicle_id)
            if st.driver_id:
                busy_driver_ids.add(st.driver_id)

    # Get available vehicles（出车中车辆不排除，仅标记）
    available_vehicles = Vehicle.query.filter(Vehicle.status != 'maintenance').all()

    # Get available drivers（出车中司机不排除，仅标记）
    available_drivers = Driver.query.filter(Driver.status != 'inactive').all()

    # Calculate settlement period labor fee for each driver
    settlement_start, settlement_end = get_settlement_range()
    start_dt = datetime.combine(settlement_start, datetime.min.time())
    end_dt = datetime.combine(settlement_end, datetime.max.time())

    driver_fees = {}
    for driver in available_drivers:
        # Completed tasks in settlement period (by departure_time)
        total_fee = db.session.query(
            db.func.coalesce(db.func.sum(Task.actual_labor_fee), 0)
        ).filter(
            Task.driver_id == driver.id,
            Task.status == 'completed',
            Task.departure_time >= start_dt,
            Task.departure_time <= end_dt
        ).scalar()
        # Scheduled tasks in settlement period
        scheduled_fee = db.session.query(
            db.func.coalesce(db.func.sum(Task.labor_fee), 0)
        ).filter(
            Task.driver_id == driver.id,
            Task.status == 'scheduled',
            Task.departure_time >= start_dt,
            Task.departure_time <= end_dt
        ).scalar()
        driver_fees[driver.id] = float(total_fee) + float(scheduled_fee)

    # Sort drivers by total labor fee ascending (lower fee first)
    sorted_drivers = sorted(available_drivers, key=lambda d: driver_fees.get(d.id, 0))

    return jsonify({
        'code': 200,
        'data': {
            'vehicles': [{**v.to_dict(), 'is_busy': v.id in busy_vehicle_ids} for v in available_vehicles],
            'drivers': [{
                **d.to_dict(),
                'total_labor_fee': driver_fees.get(d.id, 0),
                'is_busy': d.id in busy_driver_ids
            } for d in sorted_drivers],
            'task_start': task_start.strftime('%Y-%m-%d %H:%M'),
            'task_end': task_end.strftime('%Y-%m-%d %H:%M'),
            'settlement_start': settlement_start.strftime('%m月%d日'),
            'settlement_end': settlement_end.strftime('%m月%d日')
        }
    })


@app.route('/api/tasks/<int:task_id>/schedule', methods=['POST'])
@login_required
def schedule_task(task_id):
    """Assign vehicles and drivers to a task."""
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})
    data = request.get_json()
    
    # 支持单个和多个排班
    assignments = data.get('assignments', [])
    if not assignments:
        # 兼容旧的单个排班
        vehicle_id = data.get('vehicle_id')
        driver_id = data.get('driver_id')
        if vehicle_id and driver_id:
            assignments = [{'vehicle_id': vehicle_id, 'driver_id': driver_id}]

    if not assignments:
        return jsonify({'code': 400, 'msg': '请选择车辆和司机'})

    # 验证时间冲突
    task_start = task.departure_time
    task_end = task.return_time if task.return_time else task_start + timedelta(days=task.rental_days or 1)
    is_self_drive = task.self_drive or False

    # 所有车辆都需选择司机（允许重叠排班）
    for a in assignments:
        vid = a.get('vehicle_id')
        did = a.get('driver_id')
        if not vid:
            return jsonify({'code': 400, 'msg': '请选择车辆'})
        if not is_self_drive and not did:
            return jsonify({'code': 400, 'msg': '请选择司机'})

    # 清除旧的车辆分配
    TaskVehicle.query.filter_by(task_id=task_id).delete()

    # 创建新的车辆分配
    for a in assignments:
        tv = TaskVehicle(
            task_id=task_id,
            vehicle_id=a.get('vehicle_id'),
            driver_id=a.get('driver_id'),
            status='scheduled'
        )
        db.session.add(tv)

    # 更新备注
    remark = data.get('remark')
    if remark is not None:
        task.remark = remark

    # 排班时临时调整内外部车辆后重算的费用
    for field in ('external_rental', 'labor_fee', 'estimated_cost', 'estimated_profit'):
        if field in data and data[field] is not None:
            setattr(task, field, data[field])

    # 设置主车辆/司机为第一个分配
    task.vehicle_id = assignments[0].get('vehicle_id')
    task.driver_id = assignments[0].get('driver_id')
    task.status = 'scheduled'
    
    # 记录排班时车辆的当前里程作为起始里程
    if task.start_mileage == 0:
        first_vehicle = Vehicle.query.get(assignments[0].get('vehicle_id'))
        if first_vehicle:
            task.start_mileage = first_vehicle.mileage or 0

    # 更新相关车辆状态
    for a in assignments:
        vehicle = Vehicle.query.get(a.get('vehicle_id'))
        if vehicle:
            vehicle.status = 'busy'

    db.session.commit()
    return jsonify({'code': 200, 'msg': '排班成功', 'data': task.to_dict()})


# ==================== Complete Task ====================

@app.route('/api/tasks/<int:task_id>/complete', methods=['POST'])
@login_required
def complete_task(task_id):
    """Mark a task as completed with actual fees."""
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})
    data = request.get_json()

    task.actual_fuel_fee = data.get('actual_fuel_fee', 0)
    task.actual_bridge_fee = data.get('actual_bridge_fee', 0)
    task.actual_labor_fee = data.get('actual_labor_fee', 0)
    task.other_fee = data.get('other_fee', 0)
    task.parking_fee = data.get('parking_fee', 0)
    fuel_paid = data.get('fuel_paid_by_client', False)
    bridge_paid = data.get('bridge_paid_by_client', False)
    parking_paid = data.get('parking_paid_by_client', False)
    other_paid = data.get('other_paid_by_client', False)

    task.remark = data.get('remark', '')
    task.is_paid = data.get('is_paid', False)
    paid_date = data.get('paid_date')
    task.paid_date = datetime.strptime(paid_date, '%Y-%m-%d') if paid_date else None
    task.paid_method = data.get('paid_method', '')
    
    # 处理回程时间（自驾车任务可能在此时填写）
    return_time = data.get('return_time')
    if return_time and not task.return_time:
        task.return_time = datetime.strptime(return_time, '%Y-%m-%d %H:%M')
        task.rental_days = calc_rental_days(task.departure_time, task.return_time)

    # 处理租车费
    rental_fee = data.get('rental_fee')
    if rental_fee is not None:
        task.rental_fee = rental_fee
    elif task.rental_bill_mode == 'daily' and task.return_time:
        # 按天计费：补录回程后自动算总租车费
        task.rental_fee = round((task.rental_daily_rate or 0) * (task.rental_days or 0), 2)

    # 计算成本和利润
    if task.external_vehicle:
        # 全部外部车辆：自驾车按¥50/天提成，其余按10%提成
        if task.self_drive:
            # 自驾车：利润 = 租车费（按计费方式） + 客户自付 − 公司支付
            task.actual_labor_fee = 0
            _income = (task.rental_fee or 0)
            if fuel_paid:
                _income += (task.actual_fuel_fee or 0)
            if bridge_paid:
                _income += (task.actual_bridge_fee or 0)
            if parking_paid:
                _income += (task.parking_fee or 0)
            if other_paid:
                _income += (task.other_fee or 0)
            _cost = 0
            if not fuel_paid:
                _cost += (task.actual_fuel_fee or 0)
            if not bridge_paid:
                _cost += (task.actual_bridge_fee or 0)
            if not parking_paid:
                _cost += (task.parking_fee or 0)
            if not other_paid:
                _cost += (task.other_fee or 0)
            task.final_profit = round(_income - _cost, 2)
        else:
            task.actual_fuel_fee = 0
            task.actual_bridge_fee = 0
            task.actual_labor_fee = 0
            task.final_profit = round((task.rental_fee or 0) * 0.1 - (task.other_fee or 0), 2)
        task.actual_cost = round((task.rental_fee or 0) - task.final_profit, 2)
    else:
        # 内部/混合：内部车费 − 实际成本 + 外部车费×10%
        ext_rental = task.external_rental or 0
        internal_rental = (task.rental_fee or 0) - ext_rental
        task.actual_cost = task.actual_fuel_fee + task.actual_bridge_fee + task.actual_labor_fee + task.other_fee
        task.final_profit = round(internal_rental + ext_rental * 0.1 - task.actual_cost, 2)

    # 处理里程数（外部车辆跳过）
    if not task.external_vehicle:
        start_mileage = data.get('start_mileage', 0)
        end_mileage = data.get('end_mileage', 0)
        task.start_mileage = start_mileage
        task.end_mileage = end_mileage
        # 更新车辆里程数
        if task.vehicle_id and end_mileage > 0:
            vehicle = Vehicle.query.get(task.vehicle_id)
            if vehicle:
                vehicle.mileage = end_mileage

    task.status = 'completed'

    db.session.commit()
    return jsonify({'code': 200, 'msg': '任务已完成', 'data': task.to_dict()})


@app.route('/api/tasks/<int:task_id>/cancel', methods=['POST'])
@login_required
def cancel_task(task_id):
    """Cancel a task with a reason."""
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})
    if task.status == 'completed':
        return jsonify({'code': 400, 'msg': '已完成的任务不能取消'})
    if task.status == 'cancelled':
        return jsonify({'code': 400, 'msg': '任务已经是取消状态'})

    data = request.get_json() or {}
    reason = data.get('reason', '').strip()
    if not reason:
        return jsonify({'code': 400, 'msg': '请输入取消原因'})

    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    task.add_changes(
        [{'field': '任务状态', 'old_value': task.status, 'new_value': 'cancelled'},
         {'field': '取消原因', 'old_value': '', 'new_value': reason}],
        {'cancelled_at': now_str, 'cancel_reason': reason,
         'client_name': task.client_name,
         'departure': task.departure, 'destination': task.destination,
         'departure_time': task.departure_time.strftime('%Y-%m-%d %H:%M') if task.departure_time else '',
         'vehicle_type': task.vehicle_type or ''}
    )
    task.status = 'cancelled'

    db.session.commit()
    return jsonify({'code': 200, 'msg': '任务已取消', 'data': task.to_dict()})


@app.route('/api/tasks/<int:task_id>/invoice', methods=['POST'])
@login_required
def save_invoice(task_id):
    """Save invoice info for a completed task."""
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})

    data = request.get_json() or {}
    task.invoice_type = data.get('invoice_type', '')
    task.invoice_no = data.get('invoice_no', '')
    task.invoice_amount = data.get('invoice_amount', 0)
    invoice_date = data.get('invoice_date')
    task.invoice_date = datetime.strptime(invoice_date, '%Y-%m-%d') if invoice_date else None
    task.invoice_remark = data.get('invoice_remark', '')
    task.contract_no = data.get('contract_no', '')

    db.session.commit()
    return jsonify({'code': 200, 'msg': '发票信息已保存', 'data': task.to_dict()})


# ==================== Yunzhijia Approval ====================

_yzj_token_cache = {'token': None, 'expire': 0}


def get_yunzhijia_token(force_refresh=False):
    """获取云之家 access_token，带缓存（提前5分钟刷新）"""
    now = time.time()
    if not force_refresh and _yzj_token_cache['token'] and now < _yzj_token_cache['expire']:
        return _yzj_token_cache['token']

    ts = str(int(now * 1000))
    url = (
        f"{app.config['YUNZHIJIA_TOKEN_URL']}"
        f"?appId={app.config['YUNZHIJIA_APP_ID']}"
        f"&eid={app.config['YUNZHIJIA_EID']}"
        f"&secret={app.config['YUNZHIJIA_SECRET']}"
        f"&timestamp={ts}"
        f"&scope=team"
    )
    req = urllib.request.Request(url, method='GET',
                                headers={'User-Agent': 'charter-bus/1.0'})
    with urllib.request.urlopen(req, timeout=10) as resp:
        result = json.loads(resp.read().decode('utf-8'))

    if not result.get('success'):
        raise RuntimeError(f"获取云之家token失败: {result.get('error')}")

    token = result['data']['accessToken']
    expire_in = result['data'].get('expireIn', 7200)
    _yzj_token_cache['token'] = token
    _yzj_token_cache['expire'] = now + expire_in - 300
    return token


def build_yzj_approval_body(task, row_id=1):
    """将一条包车任务转换为云之家审批明细行"""
    if task.client_type == 'company':
        client_display = (task.client.name if task.client else task.client_name) or ''
    else:
        client_display = task.client_name or ''
    contact_display = f"{task.client_name} {task.client_phone}".strip() if task.client_name else ''

    # 车牌号和司机：优先使用 task_vehicles（多车），回退到主车辆
    task_vehicles = list(task.task_vehicles) if hasattr(task, 'task_vehicles') else []
    if task_vehicles:
        plates = [f"{i+1}.{tv.vehicle.plate_number}" for i, tv in enumerate(task_vehicles) if tv.vehicle]
        drivers = [f"{i+1}.{tv.driver.name}" for i, tv in enumerate(task_vehicles) if tv.driver]
        plate_display = ";".join(plates)
        driver_display = ";".join(drivers)
    else:
        plate_display = task.vehicle.plate_number if task.vehicle else ''
        driver_display = task.driver.name if task.driver else ''

    return {
        '_id_': str(row_id),
        'Te_0': client_display,       # 用车方
        'Te_1': contact_display,      # 联系人
        'Te_2': task.departure or '',          # 出发地点
        'Te_3': task.destination or '',        # 目的地
        'Te_4': plate_display,                  # 车牌号
        'Te_5': driver_display,                 # 驾驶司机
        'Te_6': task.departure_time.strftime('%Y-%m-%d %H:%M') if task.departure_time else '',  # 出车时间
        'Te_7': task.return_time.strftime('%Y-%m-%d %H:%M') if task.return_time else '',        # 回程时间
        'Te_8': task.vehicle_type or '',        # 车辆类型
        'Te_9': str(task.mileage) if task.mileage else '',  # 里程
        'Te_10': str(task.rental_fee) if task.rental_fee else '',  # 租车费
        'Te_11': str(task.fuel_fee) if task.fuel_fee else '',     # 油电费
        'Te_12': str(task.bridge_fee) if task.bridge_fee else '', # 桥路费
        'Te_13': str(task.labor_fee) if task.labor_fee else '',   # 司机人工费
        'Te_14': str(task.estimated_cost) if task.estimated_cost else '',   # 预计成本
        'Te_15': str(task.estimated_profit) if task.estimated_profit else '', # 预估利润
        'Te_16': str(task.rental_days) if task.rental_days else '',  # 天数
    }


# 根据车辆所属公司选择审批模板（带"测试"后缀的版本）
_APPROVAL_TEMPLATE_MAP = {
    '国顺司': '0e1d321692a9441fa24db3bb3776a7d9',
    '国开司': '3d50bcac14d947a5a006d64187b8fa5b',
    '外单位': '134dc1d64c964b68870e5a2665baac0d',
}


def get_approval_serial(token, form_inst_id, form_code_id):
    """通过 viewFormInst 获取审批流水号（_S_SERIAL）"""
    try:
        url = (
            f"{app.config['YUNZHIJIA_HOST']}"
            f"/gateway/workflow/form/thirdpart/viewFormInst"
            f"?accessToken={token}"
        )
        body = json.dumps({
            'formInstId': form_inst_id,
            'formCodeId': form_code_id,
        }, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(url, data=body, method='POST',
                                    headers={'Content-Type': 'application/json; charset=utf-8'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode('utf-8'))
        if result.get('errorCode') == 0:
            widgets = (result.get('data') or {}).get('formInfo', {}).get('widgetMap', {})
            return widgets.get('_S_SERIAL', {}).get('value', '')
    except Exception:
        pass
    return ''


@app.route('/api/tasks/submit-approval', methods=['POST'])
@login_required
def submit_approval():
    """批量发起云之家审批，task_ids 为任务ID列表，按车辆所属公司自动选模板"""
    data = request.get_json()
    task_ids = data.get('task_ids', [])
    if not task_ids:
        return jsonify({'code': 400, 'msg': '请选择至少一个任务'})

    # 查询任务（只允许已排班）
    tasks = Task.query.filter(Task.id.in_(task_ids)).all()
    if not tasks:
        return jsonify({'code': 404, 'msg': '未找到任务'})

    eligible = [t for t in tasks if t.status == 'scheduled']
    if not eligible:
        return jsonify({'code': 400, 'msg': '所选任务中没有已排班的任务'})

    # 过滤掉已过出车时间的任务
    now = datetime.now()
    past_tasks = [t for t in eligible if t.departure_time and t.departure_time <= now]
    if past_tasks:
        names = [f"ID{t.id}({t.departure}→{t.destination})" for t in past_tasks]
        return jsonify({'code': 400, 'msg': f'以下任务已过出车时间，禁止发起审批：{", ".join(names)}'})

    # 过滤掉已发起或已通过审批的任务（已拒绝/已撤销可重新发起）
    blocked_status = {'submitted', 'approved'}
    already = [t for t in eligible if getattr(t, 'yzj_approval_status', '') in blocked_status]
    if already:
        eligible = [t for t in eligible if t not in already]

    if not eligible:
        return jsonify({'code': 400, 'msg': '所选任务均已发起过审批或已通过，无法重复提交'})

    # 大众司不走审批流程，自动跳过
    skipped_dazhong = [t for t in eligible if (t.vehicle.company if t.vehicle else '') == '大众司']
    if skipped_dazhong:
        eligible = [t for t in eligible if t not in skipped_dazhong]

    if not eligible:
        return jsonify({'code': 400, 'msg': '所选任务均为大众司车辆，无需发起审批'})

    # 按车辆所属公司分组
    grouped = {}
    for t in eligible:
        company = (t.vehicle.company if t.vehicle else '') or '外单位'
        grouped.setdefault(company, []).append(t)

    # 逐组发起审批
    results = []
    for company, group_tasks in grouped.items():
        template_id = _APPROVAL_TEMPLATE_MAP.get(company, _APPROVAL_TEMPLATE_MAP['外单位'])

        first = group_tasks[0]
        if len(group_tasks) == 1:
            title = f"包车审批 - {first.departure}→{first.destination} {first.departure_time.strftime('%Y-%m-%d')}"
        else:
            title = f"包车审批 - {first.departure}→{first.destination} 等{len(group_tasks)}条"

        detail_rows = [build_yzj_approval_body(t, idx) for idx, t in enumerate(group_tasks, start=1)]

        try:
            token = get_yunzhijia_token()
        except Exception as e:
            return jsonify({'code': 500, 'msg': f'获取云之家token失败: {str(e)}'})

        # 使用当前登录用户的 OpenID，未配置则使用默认值
        current_user = User.query.get(session['user_id'])
        creator_openid = (current_user.yunzhijia_openid or '').strip()
        if not creator_openid:
            return jsonify({'code': 400, 'msg': '请先在权限控制中绑定您的云之家ID'})

        payload = {
            'formCodeId': template_id,
            'creator': creator_openid,
            'skipWidgetAuthorityCheck': True,
            'useAlias': False,
            'requestId': str(uuid.uuid4()),
            'widgetValue': {'_S_TITLE': title},
            'details': {'Dd_0': {'widgetValue': detail_rows}},
        }

        def do_create_inst(accessToken):
            url = (
                f"{app.config['YUNZHIJIA_HOST']}"
                f"/gateway/workflow/form/thirdpart/createInst"
                f"?accessToken={accessToken}"
            )
            body_bytes = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            req = urllib.request.Request(
                url, data=body_bytes, method='POST',
                headers={'Content-Type': 'application/json; charset=utf-8', 'User-Agent': 'charter-bus/1.0'},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode('utf-8'))

        try:
            result = do_create_inst(token)
        except Exception:
            return jsonify({'code': 500, 'msg': '调用云之家接口失败，请稍后重试'})

        if result.get('errorCode') in (10000401, 1101030):
            try:
                token = get_yunzhijia_token(force_refresh=True)
                result = do_create_inst(token)
            except Exception:
                return jsonify({'code': 500, 'msg': '云之家认证失败，请稍后重试'})

        if result.get('errorCode') == 0:
            inst_data = result.get('data', {})
            form_inst_id = inst_data.get('formInstId', '')
            flow_inst_id = inst_data.get('flowInstId', '')

            # 获取流水号
            serial = get_approval_serial(token, form_inst_id, template_id)

            # 标记这批任务已发起审批，记录审批实例信息
            for t in group_tasks:
                t.yzj_approval_status = 'submitted'
                t.yzj_flow_inst_id = flow_inst_id
                t.yzj_form_inst_id = form_inst_id
                t.yzj_serial = serial
            db.session.commit()

            results.append({
                'company': company,
                'template': template_id,
                'count': len(group_tasks),
                'serial': serial,
                'flowInstId': flow_inst_id,
                'formInstId': form_inst_id,
                'data': inst_data,
            })
        else:
            error_msg = result.get('error') or result.get('msg') or '未知错误'
            return jsonify({'code': 500, 'msg': f'{company}审批失败: {error_msg}'})

    total = sum(r['count'] for r in results)
    return jsonify({
        'code': 200,
        'msg': f'审批已发起，共{total}条明细（{len(results)}个模板）',
        'data': results,
    })


@app.route('/api/yunzhijia/callback', methods=['GET', 'POST'])
def yunzhijia_callback():
    """
    云之家审批回调接口。

    审批状态变更时，云之家会 POST 此接口通知。
    需在云之家开发者后台配置回调地址：
        https://你的域名/api/yunzhijia/callback

    云之家回调数据是加密的，需要配置 Token 和 EncodingAESKey 进行解密。
    """
    # GET 请求 - 可能是云之家的验证请求
    if request.method == 'GET':
        app.logger.info(f"云之家回调(GET): args={dict(request.args)}")
        # 返回成功，云之家可能需要验证接口可用性
        return jsonify({'code': 200, 'msg': 'ok'})

    # POST 请求 - 审批状态变更通知
    raw_data = request.get_data(as_text=True)

    # 尝试解密数据
    data = {}
    aes_key = app.config.get('YUNZHIJIA_CALLBACK_AES_KEY', '')

    if aes_key and raw_data:
        try:
            # 尝试解析JSON获取加密数据
            json_data = json.loads(raw_data)
            encrypted_content = json_data.get('content', '') or json_data.get('data', '')
            if encrypted_content:
                data = decrypt_yzj_callback(encrypted_content, aes_key) or {}
        except json.JSONDecodeError:
            # 如果不是JSON，可能是直接的加密字符串
            try:
                data = decrypt_yzj_callback(raw_data, aes_key) or {}
            except Exception as e:
                app.logger.error(f"云之家回调解密失败: {e}")
        except Exception as e:
            app.logger.error(f"云之家回调解密失败: {e}")

    # 如果解密失败，尝试直接解析
    if not data:
        try:
            data = json.loads(raw_data) if raw_data else {}
        except Exception:
            data = {}
    if not data:
        data = dict(request.args)

    # 提取字段
    flow_inst_id = data.get('flowInstId', '') or data.get('flow_inst_id', '')
    form_inst_id = data.get('formInstId', '') or data.get('form_inst_id', '')
    action_type = data.get('actionType', '') or data.get('action_type', '') or data.get('action', '')

    # 如果顶层没有，尝试从data子对象获取
    if isinstance(data.get('data'), dict):
        inner = data['data']
        flow_inst_id = flow_inst_id or inner.get('flowInstId', '') or inner.get('flow_inst_id', '')
        form_inst_id = form_inst_id or inner.get('formInstId', '') or inner.get('form_inst_id', '')
        action_type = action_type or inner.get('actionType', '') or inner.get('action_type', '') or inner.get('action', '')

    # 从表单数据中提取流水号（云之家大众回调只发送表单数据，需要通过流水号匹配任务）
    serial_number = ''
    if isinstance(data.get('data'), dict):
        form_info = data['data'].get('formInfo', {})
        widget_map = form_info.get('widgetMap', {})
        serial_widget = widget_map.get('_S_SERIAL', {})
        serial_number = serial_widget.get('value', '')

    app.logger.info(f"云之家回调: serial={serial_number}, flowInstId={flow_inst_id}")

    # 查找关联任务
    tasks = []
    if flow_inst_id or form_inst_id:
        tasks = Task.query.filter(
            (Task.yzj_flow_inst_id == flow_inst_id) | (Task.yzj_form_inst_id == form_inst_id)
        ).all()
    elif serial_number:
        tasks = Task.query.filter(Task.yzj_serial == serial_number).all()

    if not tasks:
        app.logger.warning(f"云之家回调未找到关联任务: serial={serial_number}")
        return jsonify({'code': 200, 'msg': '无关联任务'})

    # 查询审批状态（通过云之家API）
    flow_inst_id_to_query = tasks[0].yzj_flow_inst_id
    if flow_inst_id_to_query:
        try:
            token = get_yunzhijia_token()
            query_url = (
                f"{app.config['YUNZHIJIA_HOST']}"
                f"/gateway/workflow/form/thirdpart/getFlowStatus"
                f"?accessToken={token}"
            )
            query_body = json.dumps({'flowInstId': flow_inst_id_to_query}, ensure_ascii=False).encode('utf-8')
            req = urllib.request.Request(
                query_url, data=query_body, method='POST',
                headers={'Content-Type': 'application/json; charset=utf-8', 'User-Agent': 'charter-bus/1.0'},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                result = json.loads(resp.read().decode('utf-8'))

                # 解析审批状态
                if result.get('errorCode') == 0:
                    flow_data = result.get('data', {})
                    # data可能是字符串(如"FINISH")或对象
                    if isinstance(flow_data, str):
                        flow_status = flow_data
                    else:
                        flow_status = flow_data.get('flowStatus', '') if isinstance(flow_data, dict) else ''

                    # 更新任务状态
                    status_map = {
                        'FINISH': 'approved',
                        'agree': 'approved',
                        'completed': 'approved',
                        'reject': 'rejected',
                        'revoke': '',
                    }
                    new_status = status_map.get(flow_status, '')
                    for t in tasks:
                        t.yzj_approval_status = new_status
                    db.session.commit()
                    app.logger.info(f"已更新 {len(tasks)} 条任务审批状态: {serial_number} -> {new_status or flow_status}")
                else:
                    app.logger.warning(f"查询审批状态失败: {result.get('error', 'unknown')}")
        except Exception as e:
            app.logger.error(f"查询审批状态异常: {e}")

    return jsonify({'code': 200, 'msg': 'ok'})


# ==================== Reports ====================

@app.route('/api/reports/by-client', methods=['GET'])
@login_required
def report_by_client():
    client = request.args.get('client', '')
    client_type = request.args.get('client_type', '')
    paid_method = request.args.get('paid_method', '')
    is_paid = request.args.get('is_paid', '')
    is_invoiced = request.args.get('is_invoiced', '')
    month = request.args.get('month', '')
    year = request.args.get('year', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')

    query = Task.query.filter(Task.status == 'completed')
    if client_type == 'selfdrive':
        query = query.filter(Task.self_drive == True)
    elif client_type:
        query = query.filter(Task.client_type == client_type)
    if client:
        query = query.filter(db.or_(
            Task.client_name.like(f'%{client}%'),
            Task.client.has(Client.name.like(f'%{client}%'))
        ))
    if paid_method:
        query = query.filter(Task.paid_method == paid_method)
    if is_paid == '1':
        query = query.filter(Task.is_paid == True)
    elif is_paid == '0':
        query = query.filter(Task.is_paid == False)
    if is_invoiced == '1':
        query = query.filter(Task.invoice_no != '')
    elif is_invoiced == '0':
        query = query.filter((Task.invoice_no == '') | (Task.invoice_no.is_(None)))
    if month:
        query = query.filter(db.func.date_format(Task.departure_time, '%Y-%m') == month)
    if year:
        query = query.filter(db.func.date_format(Task.departure_time, '%Y') == year)
    if start_date:
        query = query.filter(Task.departure_time >= start_date)
    if end_date:
        query = query.filter(Task.departure_time <= end_date + ' 23:59:59')

    tasks = query.order_by(Task.departure_time.desc()).all()
    task_list = [t.to_dict() for t in tasks]

    total_rental = sum(t.rental_fee for t in tasks)
    total_actual_cost = sum(t.actual_cost for t in tasks)
    total_final_profit = sum(t.final_profit for t in tasks)

    return jsonify({
        'code': 200,
        'data': {
            'tasks': task_list,
            'summary': {
                'total_tasks': len(tasks),
                'total_rental_fee': total_rental,
                'total_actual_cost': total_actual_cost,
                'total_final_profit': total_final_profit
            }
        }
    })


@app.route('/api/reports/by-driver', methods=['GET'])
@login_required
def report_by_driver():
    driver_id = request.args.get('driver_id', type=int)
    client_type = request.args.get('client_type', '')
    paid_method = request.args.get('paid_method', '')
    is_paid = request.args.get('is_paid', '')
    is_invoiced = request.args.get('is_invoiced', '')
    month = request.args.get('month', '')
    year = request.args.get('year', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')

    query = Task.query.filter(Task.driver_id.isnot(None), Task.status == 'completed')
    if client_type == 'selfdrive':
        query = query.filter(Task.self_drive == True)
    elif client_type:
        query = query.filter(Task.client_type == client_type)
    if driver_id:
        query = query.filter(Task.driver_id == driver_id)
    if paid_method:
        query = query.filter(Task.paid_method == paid_method)
    if is_paid == '1':
        query = query.filter(Task.is_paid == True)
    elif is_paid == '0':
        query = query.filter(Task.is_paid == False)
    if is_invoiced == '1':
        query = query.filter(Task.invoice_no != '')
    elif is_invoiced == '0':
        query = query.filter((Task.invoice_no == '') | (Task.invoice_no.is_(None)))
    if month:
        query = query.filter(db.func.date_format(Task.departure_time, '%Y-%m') == month)
    if year:
        query = query.filter(db.func.date_format(Task.departure_time, '%Y') == year)
    if start_date:
        query = query.filter(Task.departure_time >= start_date)
    if end_date:
        query = query.filter(Task.departure_time <= end_date + ' 23:59:59')

    tasks = query.order_by(Task.departure_time.desc()).all()

    # Group by driver
    driver_stats = {}
    for t in tasks:
        did = t.driver_id
        if did not in driver_stats:
            driver_stats[did] = {
                'driver_name': t.driver.name if t.driver else '未知',
                'driver_phone': t.driver.phone if t.driver else '',
                'task_count': 0,
                'total_labor_fee': 0,
                'total_actual_labor_fee': 0,
                'tasks': []
            }
        driver_stats[did]['task_count'] += 1
        driver_stats[did]['total_labor_fee'] += t.labor_fee
        driver_stats[did]['total_actual_labor_fee'] += t.actual_labor_fee
        driver_stats[did]['tasks'].append(t.to_dict())

    return jsonify({
        'code': 200,
        'data': list(driver_stats.values())
    })


@app.route('/api/reports/by-vehicle', methods=['GET'])
@login_required
def report_by_vehicle():
    vehicle_id = request.args.get('vehicle_id', type=int)
    client_type = request.args.get('client_type', '')
    company = request.args.get('company', '')
    paid_method = request.args.get('paid_method', '')
    is_paid = request.args.get('is_paid', '')
    is_invoiced = request.args.get('is_invoiced', '')
    month = request.args.get('month', '')
    year = request.args.get('year', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')

    query = Task.query.filter(Task.vehicle_id.isnot(None), Task.status == 'completed')
    if client_type == 'selfdrive':
        query = query.filter(Task.self_drive == True)
    elif client_type:
        query = query.filter(Task.client_type == client_type)
    if company:
        companies = [c for c in company.split(',') if c]
        query = query.join(Vehicle, Task.vehicle_id == Vehicle.id).filter(Vehicle.company.in_(companies))
    if vehicle_id:
        query = query.filter(Task.vehicle_id == vehicle_id)
    if paid_method:
        query = query.filter(Task.paid_method == paid_method)
    if is_paid == '1':
        query = query.filter(Task.is_paid == True)
    elif is_paid == '0':
        query = query.filter(Task.is_paid == False)
    if is_invoiced == '1':
        query = query.filter(Task.invoice_no != '')
    elif is_invoiced == '0':
        query = query.filter((Task.invoice_no == '') | (Task.invoice_no.is_(None)))
    if month:
        query = query.filter(db.func.date_format(Task.departure_time, '%Y-%m') == month)
    if year:
        query = query.filter(db.func.date_format(Task.departure_time, '%Y') == year)
    if start_date:
        query = query.filter(Task.departure_time >= start_date)
    if end_date:
        query = query.filter(Task.departure_time <= end_date + ' 23:59:59')

    tasks = query.order_by(Task.departure_time.desc()).all()

    vehicle_stats = {}
    for t in tasks:
        vid = t.vehicle_id
        if vid not in vehicle_stats:
            vehicle_stats[vid] = {
                'plate_number': t.vehicle.plate_number if t.vehicle else '未知',
                'vehicle_type': t.vehicle.vehicle_type if t.vehicle else '',
                'task_count': 0,
                'total_rental_fee': 0,
                'total_actual_cost': 0,
                'total_final_profit': 0,
                'tasks': []
            }
        vehicle_stats[vid]['task_count'] += 1
        vehicle_stats[vid]['total_rental_fee'] += t.rental_fee
        vehicle_stats[vid]['total_actual_cost'] += t.actual_cost
        vehicle_stats[vid]['total_final_profit'] += t.final_profit
        vehicle_stats[vid]['tasks'].append(t.to_dict())

    return jsonify({
        'code': 200,
        'data': list(vehicle_stats.values())
    })


@app.route('/api/reports/by-external-company', methods=['GET'])
@login_required
def report_by_external_company():
    """外部用车对账：按外部车属单位查询已完成任务"""
    company = request.args.get('company', '').strip()
    month = request.args.get('month', '')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')

    if not company:
        return jsonify({'code': 400, 'msg': '请选择车属单位'})

    # 该公司车辆ID
    vehicle_ids = [v.id for v in Vehicle.query.filter(Vehicle.company == company).all()]
    if not vehicle_ids:
        return jsonify({'code': 200, 'data': {'tasks': []}})

    # 有该公司车辆分配的任务
    tv = TaskVehicle.query.filter(TaskVehicle.vehicle_id.in_(vehicle_ids)).all()
    task_ids = list({t.task_id for t in tv})

    query = Task.query.filter(
        Task.id.in_(task_ids) if task_ids else Task.id == -1,
        Task.status == 'completed'
    )
    if month:
        query = query.filter(db.func.date_format(Task.departure_time, '%Y-%m') == month)
    if start_date:
        query = query.filter(Task.departure_time >= start_date)
    if end_date:
        query = query.filter(Task.departure_time <= end_date + ' 23:59:59')

    tasks = query.order_by(Task.departure_time.desc()).all()
    task_list = []
    for t in tasks:
        d = t.to_dict()
        # 该公司分配的车辆/司机
        unit_vehicles = [x for x in (t.task_vehicles or []) if x.vehicle and x.vehicle.company == company]
        d['unit_plates'] = [x.vehicle.plate_number for x in unit_vehicles if x.vehicle]
        d['unit_drivers'] = [x.driver.name for x in unit_vehicles if x.driver]
        task_list.append(d)

    return jsonify({'code': 200, 'data': {'tasks': task_list}})


# ==================== 企业微信外部联系人 ====================

@app.route('/api/wx-external-contacts', methods=['GET'])
@login_required
def get_wx_external_contacts():
    """获取企业微信外部联系人列表"""
    sender = request.args.get('sender', '') or app.config.get('WX_WORK_SENDER', '')
    if not sender:
        return jsonify({'code': 400, 'msg': '请指定发送人（sender）账号'})

    wx_client = get_wx_work_client()
    result = wx_client.get_external_contacts(sender)

    if not result.get('success'):
        return jsonify({'code': 500, 'msg': result.get('errmsg', '获取失败')})

    # 获取每个外部联系人的详情
    contacts = []
    for ext_id in result.get('external_userid', []):
        detail = wx_client.get_external_contact_detail(ext_id)
        if detail.get('success'):
            contacts.append({
                'external_userid': detail.get('external_userid', ''),
                'name': detail.get('name', ''),
                'corp_name': detail.get('corp_name', ''),
            })
        else:
            contacts.append({
                'external_userid': ext_id,
                'name': ext_id,
                'corp_name': '',
            })

    return jsonify({'code': 200, 'data': contacts})


# ==================== 排班确认 ====================

def get_wx_work_client():
    """获取企业微信客户端"""
    return WxWorkClient(
        corp_id=app.config.get('WX_WORK_CORP_ID', ''),
        agent_id=app.config.get('WX_WORK_AGENT_ID', ''),
        secret=app.config.get('WX_WORK_SECRET', '')
    )


@app.route('/api/task/<int:task_id>/push-confirm', methods=['POST'])
@login_required
def push_schedule_confirm(task_id):
    """推送排班确认消息给客户"""
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'code': 404, 'msg': '任务不存在'})

    # 检查任务状态
    if task.status not in ('scheduled', 'pending'):
        return jsonify({'code': 400, 'msg': '任务状态不允许推送确认'})

    # 检查是否已有待确认的记录
    existing = ScheduleConfirmation.query.filter_by(
        task_id=task_id,
        confirm_status='pending'
    ).first()
    if existing:
        return jsonify({'code': 400, 'msg': '该任务已有待确认的记录'})

    data = request.get_json() or {}
    wx_userid = data.get('wx_userid', '')
    custom_message = data.get('custom_message', '')

    # 获取联系人名称（优先使用联系人姓名，其次客户名称）
    contact_name = task.client_name or (task.client.name if task.client else '')
    contact_phone = task.client_phone
    if task.contact_id:
        contact = ClientContact.query.get(task.contact_id)
        if contact:
            contact_name = contact.name
            contact_phone = contact.phone or task.client_phone

    # 生成确认Token
    confirm_token = str(uuid.uuid4()).replace('-', '')

    # 创建确认记录
    confirmation = ScheduleConfirmation(
        task_id=task_id,
        customer_id=task.client_id,
        customer_name=contact_name,
        customer_phone=contact_phone,
        contact_id=task.contact_id,
        wx_userid=wx_userid,
        wx_sender=data.get('sender', ''),
        confirm_token=confirm_token,
        confirm_status='pending',
        push_time=datetime.now(),
        push_status='pending',
        created_by=session.get('user_id')
    )
    db.session.add(confirmation)
    db.session.flush()  # 获取ID

    # 保存任务快照
    task_snapshot = {
        'task_no': task.task_no or f'TASK-{task.id}' or '',
        'client_name': contact_name,
        'client_phone': contact_phone,
        'departure': task.departure,
        'destination': task.destination,
        'departure_time': task.departure_time.strftime('%Y-%m-%d %H:%M') if task.departure_time else '',
        'return_time': task.return_time.strftime('%Y-%m-%d %H:%M') if task.return_time else '',
        'vehicle_type': task.vehicle_type or '',
        'vehicle_plate': task.vehicle.plate_number if task.vehicle else '',
        'driver_name': task.driver.name if task.driver else '',
        'driver_phone': task.driver.phone if task.driver else '',
        'rental_fee': task.rental_fee,
        'rental_days': task.rental_days,
    }
    snapshot = ConfirmationSnapshot(
        confirmation_id=confirmation.id,
        snapshot_type='task',
        snapshot_data=json.dumps(task_snapshot, ensure_ascii=False)
    )
    db.session.add(snapshot)

    # 更新任务状态
    task.schedule_confirm_status = 'pending'

    # 尝试发送企业微信消息
    confirm_page_url = f"{app.config.get('CONFIRM_BASE_URL', '')}/confirm/{confirm_token}"

    # 判断是外部联系人还是内部员工
    is_external = wx_userid.startswith('wm') if wx_userid else False

    if is_external:
        # 外部联系人：直接用确认页面链接，无需OAuth
        confirm_url = confirm_page_url
    else:
        # 内部员工：使用OAuth2授权链接
        oauth_redirect_uri = f"{app.config.get('CONFIRM_BASE_URL', '')}/api/wx-oauth/callback"
        from utils.wx_work import get_oauth_url
        confirm_url = get_oauth_url(
            corp_id=app.config.get('WX_WORK_CORP_ID', ''),
            agent_id=app.config.get('WX_WORK_AGENT_ID', ''),
            redirect_uri=oauth_redirect_uri,
            state=confirm_token
        )

    if wx_userid:
        try:
            wx_client = get_wx_work_client()

            if is_external:
                # 外部联系人：企业微信不支持直接发消息，需手动发送链接
                confirmation.push_status = 'pending'
                confirmation.push_error = '外部联系人需手动发送确认链接'
            else:
                # 内部员工：使用文本卡片消息
                msg_info = format_confirm_message(task_snapshot, confirm_url)
                result = wx_client.send_textcard_message(
                    userid=wx_userid,
                    title=msg_info['title'],
                    description=msg_info['description'],
                    url=msg_info['url'],
                    btntxt=msg_info['btntxt']
                )
                if result.get('success'):
                    confirmation.push_status = 'success'
                    confirmation.msg_id = result.get('msgid', '')
                else:
                    confirmation.push_status = 'failed'
                    confirmation.push_error = result.get('errmsg', '发送失败')
        except Exception as e:
            confirmation.push_status = 'failed'
            confirmation.push_error = str(e)
    else:
        # 未配置企业微信用户ID，标记为待手动发送
        confirmation.push_status = 'pending'
        confirmation.push_error = '未配置企业微信用户ID，请手动发送确认链接'

    db.session.commit()

    return jsonify({
        'code': 200,
        'msg': '推送成功' if confirmation.push_status == 'success' else '已创建确认记录，请手动发送链接',
        'data': {
            'confirmation_id': confirmation.id,
            'confirm_url': confirm_url,
            'push_status': confirmation.push_status,
            'push_error': confirmation.push_error
        }
    })


@app.route('/api/confirmations/<int:confirmation_id>/repush', methods=['POST'])
@login_required
def repush_confirmation(confirmation_id):
    """重新推送确认消息"""
    confirmation = ScheduleConfirmation.query.get(confirmation_id)
    if not confirmation:
        return jsonify({'code': 404, 'msg': '确认记录不存在'})

    if confirmation.confirm_status != 'pending':
        return jsonify({'code': 400, 'msg': '该确认已完成，无法重新推送'})

    data = request.get_json() or {}
    wx_userid = data.get('wx_userid', '') or confirmation.wx_userid

    if not wx_userid:
        return jsonify({'code': 400, 'msg': '未配置企业微信用户ID，无法推送'})

    # 自动获取 sender：请求参数 > 确认记录 > 联系人
    sender = data.get('sender', '') or confirmation.wx_sender or ''
    if not sender and confirmation.contact_id:
        contact = ClientContact.query.get(confirmation.contact_id)
        if contact:
            sender = contact.wx_sender
    if not sender and confirmation.customer_id:
        contact = ClientContact.query.filter_by(client_id=confirmation.customer_id, wx_userid=wx_userid).first()
        if contact:
            sender = contact.wx_sender
    if not sender:
        sender = app.config.get('WX_WORK_SENDER', '')

    # 获取任务快照
    snapshot = ConfirmationSnapshot.query.filter_by(
        confirmation_id=confirmation.id,
        snapshot_type='task'
    ).first()
    task_snapshot = {}
    if snapshot:
        try:
            task_snapshot = json.loads(snapshot.snapshot_data)
        except Exception:
            pass

    confirm_page_url = f"{app.config.get('CONFIRM_BASE_URL', '')}/confirm/{confirmation.confirm_token}"
    is_external = wx_userid.startswith('wm') if wx_userid else False

    if is_external:
        confirm_url = confirm_page_url
    else:
        oauth_redirect_uri = f"{app.config.get('CONFIRM_BASE_URL', '')}/api/wx-oauth/callback"
        from utils.wx_work import get_oauth_url
        confirm_url = get_oauth_url(
            corp_id=app.config.get('WX_WORK_CORP_ID', ''),
            agent_id=app.config.get('WX_WORK_AGENT_ID', ''),
            redirect_uri=oauth_redirect_uri,
            state=confirmation.confirm_token
        )

    # 更新wx_userid
    confirmation.wx_userid = wx_userid
    confirmation.push_time = datetime.now()

    try:
        wx_client = get_wx_work_client()

        if is_external:
            # 外部联系人：企业微信不支持直接发消息，需手动发送链接
            confirmation.push_status = 'pending'
            confirmation.push_error = '外部联系人需手动发送确认链接'
        else:
            msg_info = format_confirm_message(task_snapshot, confirm_url)
            result = wx_client.send_textcard_message(
                userid=wx_userid,
                title=msg_info['title'],
                description=msg_info['description'],
                url=msg_info['url'],
                btntxt=msg_info['btntxt']
            )
            if result.get('success'):
                confirmation.push_status = 'success'
                confirmation.msg_id = result.get('msgid', '')
                confirmation.push_error = ''
            else:
                confirmation.push_status = 'failed'
                confirmation.push_error = result.get('errmsg', '发送失败')
    except Exception as e:
        confirmation.push_status = 'failed'
        confirmation.push_error = str(e)

    db.session.commit()

    msg = '推送成功'
    if confirmation.push_status == 'pending' and is_external:
        msg = '确认链接已生成，请复制发送给客户'
    elif confirmation.push_status == 'failed':
        msg = '推送失败: ' + confirmation.push_error

    return jsonify({
        'code': 200,
        'msg': msg,
        'data': {
            'push_status': confirmation.push_status,
            'push_error': confirmation.push_error,
            'confirm_url': confirm_url if is_external else ''
        }
    })


@app.route('/api/confirm/<token>', methods=['GET'])
def get_confirm_page(token):
    """获取确认页面数据（无需登录）"""
    confirmation = ScheduleConfirmation.query.filter_by(confirm_token=token).first()

    if not confirmation:
        return jsonify({'code': 404, 'msg': '确认链接无效'})

    # 获取任务快照
    snapshot = ConfirmationSnapshot.query.filter_by(
        confirmation_id=confirmation.id,
        snapshot_type='task'
    ).first()

    task_info = {}
    if snapshot:
        try:
            task_info = json.loads(snapshot.snapshot_data)
        except Exception:
            pass

    return jsonify({
        'code': 200,
        'data': {
            'task_info': task_info,
            'confirm_status': confirmation.confirm_status,
            'push_time': confirmation.push_time.strftime('%Y-%m-%d %H:%M:%S') if confirmation.push_time else None,
            'confirm_time': confirmation.confirm_time.strftime('%Y-%m-%d %H:%M:%S') if confirmation.confirm_time else None,
            'created_by_name': confirmation.creator.username if confirmation.creator else None,
            'customer_name': confirmation.customer_name,
        }
    })


@app.route('/api/confirm/<token>', methods=['POST'])
def submit_confirm(token):
    """提交确认结果（无需登录）"""
    confirmation = ScheduleConfirmation.query.filter_by(confirm_token=token).first()

    if not confirmation:
        return jsonify({'code': 404, 'msg': '确认链接无效'})

    if confirmation.confirm_status != 'pending':
        return jsonify({'code': 400, 'msg': '该确认已完成，请勿重复操作'})

    data = request.get_json() or {}
    action = data.get('action', 'confirm')
    remark = data.get('remark', '')
    phone = data.get('phone', '')

    # 更新确认记录
    confirmation.confirm_time = datetime.now()
    confirmation.confirm_ip = request.remote_addr or ''
    confirmation.confirm_device = request.headers.get('User-Agent', '')[:500]
    confirmation.confirm_remark = remark
    if phone:
        confirmation.customer_phone = phone

    if action == 'reject':
        confirmation.confirm_status = 'rejected'
        # 更新任务状态
        task = Task.query.get(confirmation.task_id)
        if task:
            task.schedule_confirm_status = 'rejected'
    else:
        confirmation.confirm_status = 'confirmed'
        # 更新任务状态
        task = Task.query.get(confirmation.task_id)
        if task:
            task.schedule_confirm_status = 'confirmed'

    db.session.commit()

    return jsonify({
        'code': 200,
        'msg': '确认成功' if action == 'confirm' else '已提交异议',
        'data': {
            'confirm_time': confirmation.confirm_time.strftime('%Y-%m-%d %H:%M:%S'),
            'confirm_status': confirmation.confirm_status
        }
    })


@app.route('/api/wx-oauth/callback', methods=['GET'])
def wx_oauth_callback():
    """企业微信OAuth2回调，获取用户信息"""
    code = request.args.get('code', '')
    state = request.args.get('state', '')  # 这里传递的是confirm_token

    if not code or not state:
        return jsonify({'code': 400, 'msg': '参数错误'})

    # 通过code获取用户信息
    wx_client = get_wx_work_client()
    user_result = get_userinfo_by_code(wx_client, code)

    if not user_result.get('success'):
        return jsonify({'code': 400, 'msg': user_result.get('errmsg', '获取用户信息失败')})

    userid = user_result.get('userid', '')
    openid = user_result.get('openid', '')

    # 获取用户详细信息（包括手机号）
    user_detail = get_user_detail(wx_client, userid)
    mobile = user_detail.get('mobile', '') if user_detail.get('success') else ''
    user_name = user_detail.get('name', '') if user_detail.get('success') else ''

    # 更新确认记录
    confirmation = ScheduleConfirmation.query.filter_by(confirm_token=state).first()
    if confirmation:
        confirmation.wx_userid = userid
        confirmation.wx_openid = openid
        if mobile:
            confirmation.customer_phone = mobile
        if user_name and not confirmation.customer_name:
            confirmation.customer_name = user_name
        db.session.commit()

    # 重定向到确认页面，带上用户信息
    confirm_url = f"{app.config.get('CONFIRM_BASE_URL', '')}/confirm/{state}"
    if mobile:
        confirm_url += f"?phone={mobile}&name={user_name}"

    return redirect(confirm_url)


@app.route('/api/wx-config', methods=['GET'])
def get_wx_config():
    """获取企业微信JS-SDK配置"""
    url = request.args.get('url', '')

    if not url:
        return jsonify({'code': 400, 'msg': '缺少url参数'})

    # 生成签名
    wx_client = get_wx_work_client()
    token = wx_client.get_access_token()

    # 获取jsapi_ticket
    ticket_url = f'https://qyapi.weixin.qq.com/cgi-bin/ticket/get?access_token={token}&type=jsapi'
    try:
        req = urllib.request.Request(ticket_url)
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode('utf-8'))
            if data.get('errcode') != 0:
                return jsonify({'code': 400, 'msg': '获取ticket失败'})
            jsapi_ticket = data.get('ticket', '')
    except Exception as e:
        return jsonify({'code': 400, 'msg': str(e)})

    # 生成签名
    noncestr = str(uuid.uuid4()).replace('-', '')[:16]
    timestamp = str(int(time.time()))
    sign_str = f'jsapi={jsapi_ticket}&noncestr={noncestr}&timestamp={timestamp}&url={url}'
    signature = hashlib.sha1(sign_str.encode('utf-8')).hexdigest()

    return jsonify({
        'code': 200,
        'data': {
            'appId': app.config.get('WX_WORK_CORP_ID', ''),
            'timestamp': timestamp,
            'nonceStr': noncestr,
            'signature': signature,
            'agentId': app.config.get('WX_WORK_AGENT_ID', '')
        }
    })


@app.route('/api/task/<int:task_id>/confirmation', methods=['GET'])
@login_required
def get_task_confirmation(task_id):
    """获取任务的确认记录"""
    confirmation = ScheduleConfirmation.query.filter_by(task_id=task_id).order_by(
        ScheduleConfirmation.created_at.desc()
    ).first()

    if not confirmation:
        return jsonify({'code': 200, 'data': None})

    return jsonify({
        'code': 200,
        'data': confirmation.to_dict()
    })


@app.route('/api/confirmations/send-batch', methods=['POST'])
@permission_required('task')
def send_batch_confirm():
    data = request.get_json()
    task_ids = data.get('task_ids', [])
    columns = data.get('columns', [])
    targets = data.get('targets', [])  # [{type:'user'|'external', id:'xxx'}]
    if not task_ids:
        return jsonify({'code': 400, 'msg': '请选择任务'})
    if not targets:
        return jsonify({'code': 400, 'msg': '请选择收件人'})

    tasks = Task.query.filter(Task.id.in_(task_ids)).all()
    if not tasks:
        return jsonify({'code': 400, 'msg': '任务不存在'})

    # 构建 markdown 表格
    col_defs = {
        'task_no': ('任务编号', lambda t: t.task_no or ''),
        'client_name': ('用车方', lambda t: t.client.name if t.client else (t.client_name or '')),
        'route': ('出发→目的', lambda t: f"{t.departure or ''}→{t.destination or ''}"),
        'departure_time': ('出车时间', lambda t: t.departure_time.strftime('%m-%d %H:%M') if t.departure_time else ''),
        'return_time': ('回程时间', lambda t: t.return_time.strftime('%m-%d %H:%M') if t.return_time else ''),
        'rental_days': ('天数', lambda t: str(t.rental_days or '')),
        'rental_fee': ('租车费', lambda t: f"¥{t.rental_fee or 0}"),
        'plate': ('车牌号', lambda t: ', '.join(f"{i+1}.{tv.vehicle.plate_number}" for i, tv in enumerate(t.task_vehicles) if tv.vehicle) or (t.vehicle.plate_number if t.vehicle else '')),
        'driver': ('司机', lambda t: ', '.join(f"{i+1}.{tv.driver.name}" for i, tv in enumerate(t.task_vehicles) if tv.driver) or (t.driver.name if t.driver else '')),
        'company': ('车属公司', lambda t: t.vehicle.company if t.vehicle else ''),
        'status': ('状态', lambda t: {'pending':'待排班','scheduled':'已排班','completed':'已完成','cancelled':'已取消'}.get(t.status, t.status)),
        'paid': ('收款', lambda t: '已收' if t.is_paid else '未收'),
        'remark': ('备注', lambda t: t.remark or ''),
    }
    if not columns:
        columns = ['task_no', 'client_name', 'route', 'departure_time', 'plate', 'driver', 'status']

    headers = [col_defs[c][0] for c in columns if c in col_defs]
    lines = [f"| {' | '.join(headers)} |", f"| {' | '.join(['---'] * len(headers))} |"]
    for t in tasks:
        vals = [col_defs[c][1](t) for c in columns if c in col_defs]
        lines.append(f"| {' | '.join(vals)} |")

    md_content = f"**📋 任务通知** ({len(tasks)}条)\n\n" + '\n'.join(lines)

    wx_client = get_wx_work_client()
    user = User.query.get(session['user_id'])
    sender = user.wx_sender if user and user.wx_sender else ''
    summary_url = f"{app.config.get('CONFIRM_BASE_URL', '').rstrip('/')}/summary"

    # 统一格式：月日-时分，出发--目的，安排{座位}座车{车牌}，司机：{姓名} {电话}（车费{金额}元）
    from collections import OrderedDict
    groups = OrderedDict()
    for t in tasks:
        client = t.client.name if t.client else (t.client_name or '')
        if client not in groups:
            groups[client] = []
        dep = t.departure_time.strftime('%-m月%-d日-%H:%M') if t.departure_time else ''
        dest_parts = []
        for tv in t.task_vehicles:
            cap = tv.vehicle.capacity if tv.vehicle else ''
            plate = tv.vehicle.plate_number if tv.vehicle else ''
            drv_name = tv.driver.name if tv.driver else ''
            drv_phone = tv.driver.phone if tv.driver else ''
            cap_str = f"{cap}座车" if cap else "车"
            fee = f"（车费{int(t.rental_fee) if t.rental_fee and t.rental_fee == int(t.rental_fee) else t.rental_fee}元）" if t.rental_fee else ''
            dest_parts.append(f"安排{cap_str}{plate}，司机：{drv_name} {drv_phone}{fee}")
        if not dest_parts:
            fee = f"（车费{int(t.rental_fee) if t.rental_fee and t.rental_fee == int(t.rental_fee) else t.rental_fee}元）" if t.rental_fee else ''
            dest_parts.append(f"司机：{t.driver.name if t.driver else ''} {t.driver.phone if t.driver else ''}{fee}")
        line = f"{dep}，{t.departure or ''}--{t.destination or ''}，" + "；".join(dest_parts)
        groups[client].append(line)
    txt_lines = []
    for client, items in groups.items():
        txt_lines.append(client)
        for item in items:
            txt_lines.append(item)
    txt_content = '\n'.join(txt_lines)

    results = []
    for target in targets:
        try:
            if target.get('type') == 'user':
                r = wx_client.send_markdown_message(target['id'], md_content)
            else:
                # 外部联系人：纯文本表格
                if not sender:
                    results.append({'target': target, 'success': False, 'msg': '当前用户未配置企微UserID（权限控制→编辑用户）'})
                    continue
                r = wx_client.send_external_text_message(target['id'], sender, txt_content)
            results.append({'target': target, 'success': r.get('errcode', 1) == 0, 'msg': r.get('errmsg', '')})
        except Exception as e:
            results.append({'target': target, 'success': False, 'msg': str(e)[:100]})

    success = sum(1 for r in results if r['success'])
    return jsonify({'code': 200, 'data': {'sent': success, 'failed': len(results) - success, 'results': results}})


@app.route('/api/wechat/upload-image', methods=['POST'])
@permission_required('task')
def upload_wechat_image():
    data = request.get_json()
    image_b64 = data.get('image', '')
    if not image_b64:
        return jsonify({'code': 400, 'msg': '缺少图片数据'})
    try:
        wx_client = get_wx_work_client()
        result = wx_client.upload_temp_image(image_b64)
        if result.get('errcode', 1) == 0:
            return jsonify({'code': 200, 'data': {'media_id': result['media_id']}})
        return jsonify({'code': 500, 'msg': result.get('errmsg', '上传失败')})
    except Exception as e:
        return jsonify({'code': 500, 'msg': str(e)[:200]})


@app.route('/api/wechat/send-image', methods=['POST'])
@permission_required('task')
def send_wechat_image():
    data = request.get_json()
    media_id = data.get('media_id', '')
    targets = data.get('targets', [])
    if not media_id or not targets:
        return jsonify({'code': 400, 'msg': '缺少参数'})
    wx_client = get_wx_work_client()
    results = []
    for target in targets:
        try:
            r = wx_client.send_image_message(target['id'], media_id)
            results.append({'target': target, 'success': r.get('errcode', 1) == 0, 'msg': r.get('errmsg', '')})
        except Exception as e:
            results.append({'target': target, 'success': False, 'msg': str(e)[:100]})
    success = sum(1 for r in results if r['success'])
    return jsonify({'code': 200, 'data': {'sent': success, 'failed': len(results) - success}})


@app.route('/api/confirmations/summary-link', methods=['GET'])
@login_required
def get_summary_link():
    import uuid
    token = uuid.uuid4().hex[:32]
    # 保存筛选条件到 token
    task_ids_raw = request.args.get('task_ids', '') or ''
    task_ids = []
    for part in task_ids_raw.split(','):
        part = part.strip()
        if part.isdigit():
            task_ids.append(int(part))
    if len(task_ids) > 1000:
        task_ids = task_ids[:1000]
    filter_params = {
        'status': request.args.get('status', ''),
        'client': request.args.get('client', ''),
        'company': request.args.get('company', ''),
        'start_date': request.args.get('start_date', ''),
        'end_date': request.args.get('end_date', ''),
        'task_ids': task_ids,
    }
    SystemConfig.set(f'summary_token_{token}', json.dumps(filter_params, ensure_ascii=False))
    base = app.config.get('CONFIRM_BASE_URL', '').rstrip('/')
    url = f"/summary/{token}"
    return jsonify({'code': 200, 'data': {'url': url, 'full_url': f'{base}{url}'}})


@app.route('/api/summary/<token>', methods=['GET'])
def get_summary_by_token(token):
    """公开接口：按token返回任务汇总数据（无需登录）"""
    cfg = SystemConfig.get(f'summary_token_{token}')
    if not cfg:
        return jsonify({'code': 404, 'msg': '链接无效或已过期'}), 404
    try:
        params = json.loads(cfg)
    except (json.JSONDecodeError, ValueError):
        params = {}

    query = Task.query.options(
        selectinload(Task.task_vehicles).selectinload(TaskVehicle.vehicle),
        selectinload(Task.task_vehicles).selectinload(TaskVehicle.driver),
        selectinload(Task.vehicle),
        selectinload(Task.driver),
        selectinload(Task.client),
        selectinload(Task.contact),
    )
    # 勾选任务生成的链接：只返回指定任务（优先于其它筛选条件）
    task_ids = params.get('task_ids') or []
    if isinstance(task_ids, list) and task_ids:
        query = query.filter(Task.id.in_(task_ids))
        tasks = query.order_by(Task.departure_time.desc(), Task.created_at.desc()).limit(1000).all()
        return jsonify({'code': 200, 'data': [t.to_dict() for t in tasks]})

    status = params.get('status', '')
    if status and status != 'all':
        query = query.filter(Task.status == status)
    client = params.get('client', '')
    if client:
        query = query.filter(db.or_(
            Task.client_name.like(f'%{client}%'),
            Task.client.has(Client.name.like(f'%{client}%'))
        ))
    company = params.get('company', '')
    if company:
        companies = [c for c in company.split(',') if c]
        query = query.join(Vehicle, Task.vehicle_id == Vehicle.id).filter(Vehicle.company.in_(companies))
    start_date = params.get('start_date', '')
    if start_date:
        query = query.filter(Task.departure_time >= start_date)
    end_date = params.get('end_date', '')
    if end_date:
        query = query.filter(Task.departure_time <= end_date + ' 23:59:59')

    tasks = query.order_by(Task.departure_time.desc(), Task.created_at.desc()).limit(1000).all()
    return jsonify({'code': 200, 'data': [t.to_dict() for t in tasks]})


@app.route('/api/confirmations', methods=['GET'])
@login_required
def list_confirmations():
    """获取确认记录列表"""
    status = request.args.get('status', '')
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)

    query = ScheduleConfirmation.query

    if status:
        query = query.filter_by(confirm_status=status)

    # 按创建时间倒序
    query = query.order_by(ScheduleConfirmation.created_at.desc())

    # 分页
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'code': 200,
        'data': {
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'items': [c.to_dict() for c in pagination.items]
        }
    })


@app.route('/api/confirmations/<int:confirmation_id>', methods=['DELETE'])
@login_required
def delete_confirmation(confirmation_id):
    """删除确认记录"""
    conf = ScheduleConfirmation.query.get(confirmation_id)
    if not conf:
        return jsonify({'code': 404, 'msg': '确认记录不存在'})
    # 删除关联的快照
    ConfirmationSnapshot.query.filter_by(confirmation_id=conf.id).delete()
    db.session.delete(conf)
    db.session.commit()
    return jsonify({'code': 200, 'msg': '删除成功'})


# ==================== Internal Approval ====================

DEFAULT_APPROVAL_CONFIG = {
    'default': {'levels': [
        {'name': '部门负责人', 'user_ids': []},
        {'name': '车队负责人', 'user_ids': []},
        {'name': '分管经理', 'user_ids': []},
    ]},
    'companies': {}
}


def get_approval_config():
    """读取审批流程配置"""
    raw = SystemConfig.get('approval_config')
    if raw:
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            pass
    return DEFAULT_APPROVAL_CONFIG


def resolve_flow_levels(task):
    """按任务车辆所属公司匹配审批流程，无匹配用默认流程"""
    config = get_approval_config()
    company = (task.vehicle.company or '').strip() if task.vehicle else ''
    levels = []
    if company and company in config.get('companies', {}):
        levels = config['companies'][company].get('levels', [])
    if not levels:
        levels = config.get('default', {}).get('levels', [])
    return [l for l in levels if l.get('name') and l.get('user_ids')]


def send_approval_card(step, task, level_name):
    """向审批人推送企业微信审批卡片"""
    approver = User.query.get(step.approver_user_id)
    if not approver or not approver.wx_sender:
        app.logger.warning(f"审批推送跳过: step={step.id}, 用户未配置UserID")
        step.push_status = 'failed'
        step.push_error = '审批人未配置企业微信UserID'
        return

    approval_url = f"{app.config.get('CONFIRM_BASE_URL', '')}/approval/{step.token}"
    title = f"包车审批 - {task.departure or ''}→{task.destination or ''}"
    description = (
        f"任务编号：{task.task_no or ''}\n"
        f"级别：{level_name}（第{step.level}级）\n"
        f"租车费：¥{task.rental_fee or 0} | 预估利润：¥{task.estimated_profit or 0}\n"
        f"出车时间：{task.departure_time.strftime('%Y-%m-%d %H:%M') if task.departure_time else ''}"
    )
    try:
        client = get_wx_work_client()
        result = client.send_textcard_message(
            userid=approver.wx_sender,
            title=title,
            description=description,
            url=approval_url,
            btntxt='去审批'
        )
        if result.get('success'):
            step.push_status = 'success'
        else:
            step.push_status = 'failed'
            step.push_error = result.get('errmsg', '发送失败')
    except Exception as e:
        step.push_status = 'failed'
        step.push_error = str(e)


@app.route('/api/tasks/submit-internal-approval', methods=['POST'])
@login_required
def submit_internal_approval():
    """发起内部审批（替代云之家），按公司匹配流程，逐级推送"""
    data = request.get_json()
    task_ids = data.get('task_ids', [])
    if not task_ids:
        return jsonify({'code': 400, 'msg': '请选择至少一个任务'})

    tasks = Task.query.filter(Task.id.in_(task_ids)).all()
    if not tasks:
        return jsonify({'code': 404, 'msg': '未找到任务'})

    eligible = [t for t in tasks if t.status == 'scheduled']
    if not eligible:
        return jsonify({'code': 400, 'msg': '所选任务中没有已排班的任务'})

    # 过滤已过出车时间、已有进行中/已通过审批的
    now = datetime.now()
    skipped = []
    to_submit = []
    for t in eligible:
        if t.departure_time and t.departure_time <= now:
            skipped.append(f"{t.task_no}(已过出车时间)")
            continue
        if t.yzj_approval_status in ('submitted', 'approved'):
            skipped.append(f"{t.task_no}(审批中/已通过)")
            continue
        to_submit.append(t)

    if not to_submit:
        return jsonify({'code': 400, 'msg': '没有可发起审批的任务。' + ('；'.join(skipped) if skipped else '')})

    results = []
    for t in to_submit:
        levels = resolve_flow_levels(t)
        if not levels:
            results.append({'task_no': t.task_no, 'ok': False, 'msg': '未配置审批流程'})
            continue

        # 清除旧的审批记录
        old_flow = ApprovalFlow.query.filter_by(task_id=t.id).first()
        if old_flow:
            db.session.delete(old_flow)
            db.session.flush()

        flow = ApprovalFlow(
            task_id=t.id,
            status='pending',
            current_level=1,
            total_levels=len(levels)
        )
        db.session.add(flow)
        db.session.flush()

        # 生成内部流水号
        serial = f"NB-{datetime.now().strftime('%Y%m%d')}-{flow.id:04d}"

        first_step = None
        for lv in levels:
            level_idx = levels.index(lv) + 1
            # 每级推送给配置的所有人，先操作者生效 —— 记录第一条为主步骤
            for uid in lv['user_ids']:
                step = ApprovalStep(
                    flow_id=flow.id,
                    level=level_idx,
                    level_name=lv['name'],
                    approver_user_id=uid,
                    token=uuid.uuid4().hex if level_idx == 1 else None,
                    status='pending'
                )
                db.session.add(step)
                db.session.flush()
                if level_idx == 1 and first_step is None:
                    first_step = step

        t.yzj_approval_status = 'submitted'
        t.yzj_serial = serial

        # 推送第1级
        if first_step:
            send_approval_card(first_step, t, first_step.level_name)
            db.session.flush()

        results.append({'task_no': t.task_no, 'ok': True, 'msg': f'已发起（{len(levels)}级审批）'})

    db.session.commit()

    ok_count = sum(1 for r in results if r['ok'])
    msg = f"成功发起 {ok_count} 条审批"
    if skipped:
        msg += f"；跳过 {len(skipped)} 条：{'；'.join(skipped)}"
    fail = [r['msg'] for r in results if not r['ok']]
    if fail:
        msg += f"；失败：{'；'.join(fail)}"
    return jsonify({'code': 200, 'msg': msg})


@app.route('/api/approval/<token>', methods=['GET'])
def approval_page_data(token):
    """免登录：审批页数据"""
    step = ApprovalStep.query.filter_by(token=token).first()
    if not step:
        return jsonify({'code': 404, 'msg': '链接无效或已失效'})

    flow = step.flow
    task = flow.task

    # 收集各级步骤状态（每级可能多人，取该级最早已处理的状态）
    steps_by_level = {}
    for s in flow.steps:
        steps_by_level.setdefault(s.level, []).append(s)

    levels_progress = []
    for lv in range(1, flow.total_levels + 1):
        lv_steps = steps_by_level.get(lv, [])
        lv_status = 'pending'
        lv_comment = ''
        acted_at = None
        for s in sorted(lv_steps, key=lambda x: x.id):
            if s.status != 'pending':
                lv_status = s.status
                lv_comment = s.comment or ''
                acted_at = s.acted_at.strftime('%Y-%m-%d %H:%M') if s.acted_at else None
        levels_progress.append({
            'level': lv,
            'name': lv_steps[0].level_name if lv_steps else '',
            'status': lv_status,
            'comment': lv_comment,
            'acted_at': acted_at
        })

    return jsonify({
        'code': 200,
        'data': {
            'task': {
                'task_no': task.task_no or '',
                'client_name': task.client_name or '',
                'client_company': task.client.name if task.client else '',
                'client_phone': task.client_phone or '',
                'departure': task.departure or '',
                'destination': task.destination or '',
                'departure_time': task.departure_time.strftime('%Y-%m-%d %H:%M') if task.departure_time else '',
                'return_time': task.return_time.strftime('%Y-%m-%d %H:%M') if task.return_time else '',
                'vehicle_type': task.vehicle_type or '',
                'rental_fee': task.rental_fee or 0,
                'fuel_fee': task.fuel_fee or 0,
                'bridge_fee': task.bridge_fee or 0,
                'labor_fee': task.labor_fee or 0,
                'estimated_profit': task.estimated_profit or 0,
                'self_drive': task.self_drive or False
            },
            'flow_status': flow.status,
            'current_level': flow.current_level,
            'total_levels': flow.total_levels,
            'levels': levels_progress,
            'my_step': {
                'level': step.level,
                'level_name': step.level_name,
                'status': step.status
            }
        }
    })


@app.route('/api/approval/<token>/act', methods=['POST'])
def approval_act(token):
    """免登录：审批操作（通过/拒绝）"""
    step = ApprovalStep.query.filter_by(token=token).first()
    if not step:
        return jsonify({'code': 404, 'msg': '链接无效或已失效'})
    if step.status != 'pending':
        return jsonify({'code': 400, 'msg': '该步骤已处理'})

    flow = step.flow
    task = flow.task
    if flow.status != 'pending':
        return jsonify({'code': 400, 'msg': '该审批流程已结束'})

    data = request.get_json() or {}
    action = data.get('action', '')
    comment = (data.get('comment') or '').strip()

    if action not in ('approve', 'reject'):
        return jsonify({'code': 400, 'msg': '无效操作'})

    step.status = 'approved' if action == 'approve' else 'rejected'
    step.comment = comment
    step.acted_at = datetime.now()

    if action == 'reject':
        flow.status = 'rejected'
        task.yzj_approval_status = 'rejected'
        db.session.commit()
        return jsonify({'code': 200, 'msg': '已拒绝'})

    # 通过：标记同级其他 pending 步骤为已由他人处理
    siblings = ApprovalStep.query.filter(
        ApprovalStep.flow_id == flow.id,
        ApprovalStep.level == step.level,
        ApprovalStep.id != step.id,
        ApprovalStep.status == 'pending'
    ).all()
    for s in siblings:
        s.status = 'approved'
        s.comment = '同级其他审批人已处理'
        s.acted_at = datetime.now()

    if step.level >= flow.total_levels:
        flow.status = 'approved'
        task.yzj_approval_status = 'approved'
        db.session.commit()
        return jsonify({'code': 200, 'msg': '已通过，全部审批完成'})

    # 推进到下一级
    next_level = step.level + 1
    flow.current_level = next_level
    next_steps = ApprovalStep.query.filter_by(flow_id=flow.id, level=next_level, status='pending').all()
    for ns in next_steps:
        ns.token = uuid.uuid4().hex
        send_approval_card(ns, task, ns.level_name)

    db.session.commit()
    next_name = next_steps[0].level_name if next_steps else f'第{next_level}级'
    return jsonify({'code': 200, 'msg': f'已通过，等待{next_name}审批'})


# ==================== Init DB ====================

@app.route('/api/init-db', methods=['POST'])
def init_db():
    """Initialize database tables and create admin user."""
    db.create_all()

    # 初始化车属单位表（从现有车辆数据中提取公司名）
    if VehicleCompany.query.count() == 0:
        existing_companies = db.session.query(Vehicle.company).distinct().all()
        for (name,) in existing_companies:
            if name:
                db.session.add(VehicleCompany(name=name))
        db.session.commit()

    # 给 vehicles 表增加 company 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE vehicles ADD COLUMN company VARCHAR(50) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE vehicles.company skipped (already exists)")
        db.session.rollback()

    # 给 tasks 表增加 yzj_approval_status 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN yzj_approval_status VARCHAR(20) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE tasks.yzj_approval_status skipped (already exists)")
        db.session.rollback()
    try:
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN parking_fee FLOAT DEFAULT 0"))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.debug("ALTER TABLE tasks.parking_fee skipped (already exists)")
    try:
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN fuel_paid_by_client TINYINT(1) DEFAULT 0"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN bridge_paid_by_client TINYINT(1) DEFAULT 0"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN parking_paid_by_client TINYINT(1) DEFAULT 0"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN other_paid_by_client TINYINT(1) DEFAULT 0"))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.debug("ALTER TABLE tasks client_paid fields skipped (already exists)")
    try:
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN daily_profit_rate FLOAT DEFAULT 50"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN discount FLOAT DEFAULT 0"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN fuel_paid_by_client TINYINT(1) DEFAULT 1"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN bridge_paid_by_client TINYINT(1) DEFAULT 1"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN parking_paid_by_client TINYINT(1) DEFAULT 1"))
        db.session.execute(db.text("ALTER TABLE tasks ADD COLUMN other_paid_by_client TINYINT(1) DEFAULT 1"))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.debug("ALTER TABLE tasks profit/discount/client_paid skipped")

    # 给 tasks 表增加审批实例相关字段
    for col, typedef in [
        ('yzj_flow_inst_id', "VARCHAR(50) DEFAULT ''"),
        ('yzj_form_inst_id', "VARCHAR(50) DEFAULT ''"),
        ('yzj_serial', "VARCHAR(100) DEFAULT ''"),
        ('task_no', "VARCHAR(50) DEFAULT ''"),
        ('schedule_confirm_status', "VARCHAR(20) DEFAULT ''"),
    ]:
        try:
            db.session.execute(db.text(f"ALTER TABLE tasks ADD COLUMN {col} {typedef}"))
            db.session.commit()
        except Exception:
            app.logger.debug(f"ALTER TABLE tasks.{col} skipped (already exists)")
            db.session.rollback()

    # 给 schedule_confirmations 表增加 wx_openid 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE schedule_confirmations ADD COLUMN wx_openid VARCHAR(64) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE schedule_confirmations.wx_openid skipped (already exists)")
        db.session.rollback()

    # 给 client_contacts 表增加 wx_userid 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE client_contacts ADD COLUMN wx_userid VARCHAR(64) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE client_contacts.wx_userid skipped (already exists)")
        db.session.rollback()

    # 给 client_contacts 表增加 wx_sender 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE client_contacts ADD COLUMN wx_sender VARCHAR(64) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE client_contacts.wx_sender skipped (already exists)")
        db.session.rollback()

    # 给 schedule_confirmations 表增加 wx_sender 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE schedule_confirmations ADD COLUMN wx_sender VARCHAR(64) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE schedule_confirmations.wx_sender skipped (already exists)")
        db.session.rollback()

    # 给 client_contacts 表增加 external_corp_name 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE client_contacts ADD COLUMN external_corp_name VARCHAR(100) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE client_contacts.external_corp_name skipped (already exists)")
        db.session.rollback()

    # 给 tasks 表增加收款相关字段（兼容旧库）
    for col, typedef in [
        ('remark', "TEXT"),
        ('is_paid', "TINYINT(1) DEFAULT 0"),
        ('paid_date', "DATETIME NULL"),
        ('paid_method', "VARCHAR(20) DEFAULT ''"),
        ('invoice_type', "VARCHAR(30) DEFAULT ''"),
        ('invoice_no', "VARCHAR(50) DEFAULT ''"),
        ('invoice_amount', "FLOAT DEFAULT 0"),
        ('invoice_date', "DATETIME NULL"),
        ('invoice_remark', "TEXT"),
        ('contract_no', "VARCHAR(50) DEFAULT ''"),
        ('edit_reason', "TEXT"),
        ('rental_bill_mode', "VARCHAR(10) DEFAULT 'fixed'"),
        ('rental_daily_rate', "FLOAT DEFAULT 0"),
        ('external_rental', "FLOAT DEFAULT 0"),
        ('start_mileage', "FLOAT DEFAULT 0"),
        ('end_mileage', "FLOAT DEFAULT 0"),
        ('vehicle_count', "INT DEFAULT 1"),
        ('capacity_plan', "TEXT"),
        ('self_drive', "TINYINT DEFAULT 0"),
        ('external_vehicle', "TINYINT DEFAULT 0"),
    ]:
        try:
            db.session.execute(db.text(f"ALTER TABLE tasks ADD COLUMN {col} {typedef}"))
            db.session.commit()
        except Exception:
            app.logger.debug(f"ALTER TABLE tasks.{col} skipped (already exists)")
            db.session.rollback()

    # task_vehicles 增加外部车牌列
    try:
        db.session.execute(db.text("ALTER TABLE task_vehicles ADD COLUMN external_plate VARCHAR(20) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE task_vehicles.external_plate skipped (already exists)")
        db.session.rollback()

    # 给 users 表增加 yunzhijia_openid 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE users ADD COLUMN yunzhijia_openid VARCHAR(64) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE users.yunzhijia_openid skipped (already exists)")
        db.session.rollback()

    # 给 users 表增加 wx_sender 字段（兼容旧库）
    try:
        db.session.execute(db.text("ALTER TABLE users ADD COLUMN wx_sender VARCHAR(64) DEFAULT ''"))
        db.session.commit()
    except Exception:
        app.logger.debug("ALTER TABLE users.wx_sender skipped (already exists)")
        db.session.rollback()

    # 给 vehicles 表增加新字段（兼容旧库）
    vehicle_cols = [
        ("registration_date", "VARCHAR(20) DEFAULT ''"),
        ("issue_date", "VARCHAR(20) DEFAULT ''"),
        ("usage_type", "VARCHAR(50) DEFAULT ''"),
        ("brand_model", "VARCHAR(100) DEFAULT ''"),
        ("inspection_expiry", "VARCHAR(20) DEFAULT ''"),
        ("scrap_date", "VARCHAR(20) DEFAULT ''"),
        ("insurance_expiry", "VARCHAR(20) DEFAULT ''"),
        ("mileage", "FLOAT DEFAULT 0"),
    ]
    for col_name, col_type in vehicle_cols:
        try:
            db.session.execute(db.text(f"ALTER TABLE vehicles ADD COLUMN {col_name} {col_type}"))
            db.session.commit()
        except Exception:
            app.logger.debug(f"ALTER TABLE vehicles.{col_name} skipped (already exists)")
            db.session.rollback()

    # 增加 capacity（核定在人数）列，并将旧 vehicle_type 数据迁移过去
    try:
        db.session.execute(db.text("ALTER TABLE vehicles ADD COLUMN capacity VARCHAR(20) DEFAULT ''"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    # 将旧 vehicle_type 中的在人数数据（如"7座"）迁移到 capacity
    try:
        db.session.execute(db.text("UPDATE vehicles SET capacity = vehicle_type WHERE capacity = '' AND vehicle_type != ''"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    # 初始化油电费费率默认配置
    default_fuel_rates = json.dumps([
        {"min": 31, "max": 51, "rate": 2.5},
        {"min": 15, "max": 17, "rate": 1.5},
        {"min": 7, "max": 7, "rate": 1},
        {"min": 5, "max": 5, "rate": 0.7}
    ], ensure_ascii=False)
    if not SystemConfig.query.get('fuel_rates'):
        db.session.add(SystemConfig(key='fuel_rates', value=default_fuel_rates))

    # 初始化内部审批流程默认配置
    if not SystemConfig.query.get('approval_config'):
        db.session.add(SystemConfig(
            key='approval_config',
            value=json.dumps(DEFAULT_APPROVAL_CONFIG, ensure_ascii=False)
        ))

    # 初始化全局审批方式（internal=系统审批 / yunzhijia=云之家审批）
    if not SystemConfig.query.get('approval_method'):
        db.session.add(SystemConfig(key='approval_method', value='internal'))

    # 为已有任务生成任务编号
    tasks_without_no = Task.query.filter((Task.task_no == '') | (Task.task_no.is_(None))).all()
    for t in tasks_without_no:
        t.task_no = f'TASK-{t.created_at.strftime("%Y%m%d")}-{t.id}'

    # Create admin if not exists
    if not User.query.filter_by(username='admin').first():
        admin = User(
            username='admin',
            password_hash=generate_password_hash('admin123'),
            role='admin'
        )
        admin.set_permissions(['task', 'client', 'report', 'permission', 'driver', 'vehicle', 'labor_rate'])
        db.session.add(admin)

    # Create sample drivers
    if Driver.query.count() == 0:
        sample_drivers = [
            Driver(name='张师傅', phone='13800138001'),
            Driver(name='李师傅', phone='13800138002'),
            Driver(name='王师傅', phone='13800138003'),
            Driver(name='赵师傅', phone='13800138004'),
            Driver(name='刘师傅', phone='13800138005'),
        ]
        db.session.add_all(sample_drivers)

    # Create sample vehicles
    if Vehicle.query.count() == 0:
        sample_vehicles = [
            Vehicle(plate_number='粤A12345', vehicle_type='大巴(45座)', company='国顺司'),
            Vehicle(plate_number='粤B67890', vehicle_type='中巴(25座)', company='国顺司'),
            Vehicle(plate_number='粤C11111', vehicle_type='小巴(15座)', company='国开司'),
            Vehicle(plate_number='粤D22222', vehicle_type='商务车(7座)', company='外单位'),
            Vehicle(plate_number='粤E33333', vehicle_type='大巴(45座)', company='国顺司'),
        ]
        db.session.add_all(sample_vehicles)

    # Create sample labor rates
    if LocationLaborRate.query.count() == 0:
        sample_rates = [
            LocationLaborRate(location='广州市', labor_rate=300, days=1),
            LocationLaborRate(location='深圳市', labor_rate=350, days=1),
            LocationLaborRate(location='珠海市', labor_rate=320, days=1),
            LocationLaborRate(location='佛山市', labor_rate=280, days=1),
            LocationLaborRate(location='东莞市', labor_rate=290, days=1),
        ]
        db.session.add_all(sample_rates)

    db.session.commit()
    return jsonify({'code': 200, 'msg': '数据库初始化成功，管理员账号: admin / admin123'})


if __name__ == '__main__':
    app.run(debug=True, host='127.0.0.1', port=5000, threaded=True)
