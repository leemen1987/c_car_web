"""一次性导入：线路画线_上下行分离.xlsx → route_gps_meta / route_gps_points"""
import sys, os, hashlib
from datetime import datetime
from collections import defaultdict

os.chdir('/home/xxb/c_car_web')
sys.path.insert(0, '/home/xxb/c_car_web/backend')
sys.path.insert(0, '/home/xxb/c_car_web')

from openpyxl import load_workbook
from app import app, db
from dispatch_api.models_gps import RouteGpsMeta, RouteGpsPoint

XLSX = '线路画线_上下行分离.xlsx'
EXCLUDED_ROADIDS = {'190727011328579', '190823233641815'}  # 631, 632
BATCH = 2000

def main():
    sha = hashlib.sha256(open(XLSX, 'rb').read()).hexdigest()
    print(f'SHA-256: {sha}')

    wb = load_workbook(XLSX, read_only=True, data_only=True)
    assert wb.sheetnames == ['使用说明', '线路汇总', '上行明细', '下行明细', '环线排除']

    # 读汇总
    summary_rows = list(wb['线路汇总'].iter_rows(min_row=2, values_only=True))
    assert len(summary_rows) == 41, f'汇总行数 {len(summary_rows)} != 41'
    summary = {}
    for r in summary_rows:
        roadid = str(r[2])
        summary[roadid] = {
            'roadname': r[1], 'data_date': r[3], 'bus_no': r[4], 'bus_plate': r[5],
            'dir_type': r[6], 'up_count': r[7], 'down_count': r[8], 'total': r[9],
            'up_segs': r[10], 'down_segs': r[11], 'up_km': r[12], 'down_km': r[13],
        }
    print(f'汇总: {len(summary)} 条线路')

    with app.app_context():
        db.create_all()
        print('表已创建/确认')
        # 幂等：删旧数据
        all_ids = [str(r[2]) for r in summary_rows]
        RouteGpsPoint.query.filter(RouteGpsPoint.roadid.in_(all_ids)).delete(synchronize_session=False)
        RouteGpsMeta.query.filter(RouteGpsMeta.roadid.in_(all_ids)).delete(synchronize_session=False)
        db.session.commit()
        print('旧数据已清除')

        # 写 meta
        for roadid, s in summary.items():
            if roadid in EXCLUDED_ROADIDS:
                continue
            dirs = [('up', s['up_count'], s['up_segs'], s['up_km'])]
            if s['down_count'] > 0:
                dirs.append(('down', s['down_count'], s['down_segs'], s['down_km']))
            for d, cnt, segs, km in dirs:
                meta = RouteGpsMeta(
                    roadid=roadid, roadname=s['roadname'], direction=d,
                    data_date=s['data_date'], bus_no=s['bus_no'], bus_plate=s['bus_plate'],
                    point_count=cnt, segment_count=segs, path_length_km=km,
                )
                db.session.add(meta)
        db.session.commit()
        print(f'meta 写入完成: {RouteGpsMeta.query.count()} 行')

        # 写 points
        total = 0
        for sheet_name, dir_label in [('上行明细', 'up'), ('下行明细', 'down')]:
            rows = wb[sheet_name].iter_rows(min_row=2, values_only=True)
            batch = []
            for r in rows:
                roadid = str(r[2])
                if roadid in EXCLUDED_ROADIDS:
                    continue
                pt = RouteGpsPoint(
                    roadid=roadid,
                    direction=dir_label,
                    segment_no=int(r[6]),
                    seq=int(r[7]),
                    source_seq=int(r[8]),
                    captured_at=datetime.strptime(str(r[9]), '%Y-%m-%d %H:%M:%S'),
                    lon=float(r[10]),
                    lat=float(r[11]),
                    gpscode=str(r[12]) if r[12] else '',
                    raw_direction=str(r[13]) if r[13] else '',
                )
                batch.append(pt)
                if len(batch) >= BATCH:
                    db.session.bulk_save_objects(batch)
                    db.session.commit()
                    total += len(batch)
                    batch = []
            if batch:
                db.session.bulk_save_objects(batch)
                db.session.commit()
                total += len(batch)
            print(f'{sheet_name}: 累计 {total} 行')

        print(f'points 总计: {total} 行 (预期 141158)')
        assert total == 141158, f'点数不匹配: {total} != 141158'

        # 验证 meta
        up_meta = RouteGpsMeta.query.filter_by(direction='up').count()
        down_meta = RouteGpsMeta.query.filter_by(direction='down').count()
        print(f'meta: up={up_meta}, down={down_meta} (预期 up=41, down=35)')

    wb.close()
    print('导入完成 ✅')

if __name__ == '__main__':
    main()
