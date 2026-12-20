"""一次性导入：631.xls / 632.xls 环线 GPS 数据 → route_gps_meta / route_gps_points（作为单方向 up）"""
import sys, os
from datetime import datetime

os.chdir('/home/xxb/c_car_web')
sys.path.insert(0, '/home/xxb/c_car_web/backend')
sys.path.insert(0, '/home/xxb/c_car_web')

import xlrd
from app import app, db
from dispatch_api.models_gps import RouteGpsMeta, RouteGpsPoint

FILES = [
    ('631.xls', '190727011328579', '631'),
    ('632.xls', '190823233641815', '632'),
]
BATCH = 2000


def parse_reserve2(s):
    """'lat,lng' → (lon, lat)"""
    parts = str(s).split(',')
    lat = float(parts[0])
    lng = float(parts[1])
    return lng, lat


def main():
    all_roadids = [x[1] for x in FILES]

    with app.app_context():
        db.create_all()
        # 幂等：删旧数据
        RouteGpsPoint.query.filter(RouteGpsPoint.roadid.in_(all_roadids)).delete(synchronize_session=False)
        RouteGpsMeta.query.filter(RouteGpsMeta.roadid.in_(all_roadids)).delete(synchronize_session=False)
        db.session.commit()
        print('旧数据已清除')

        total = 0
        for fname, roadid, roadname in FILES:
            wb = xlrd.open_workbook(f'/home/xxb/c_car_web/{fname}')
            sh = wb.sheet_by_index(0)
            # 校验表头
            header = [str(sh.cell_value(1, c)) for c in range(sh.ncols)]
            assert header[0] == 'roadid' and header[1] == 'billdate' and header[2] == 'gpsorder', \
                f'{fname} 表头不符: {header}'

            rows = sh.nrows - 2  # 跳过标题行和表头行
            assert rows > 0, f'{fname} 无数据'

            # 收集数据并校验
            data = []
            for r in range(2, sh.nrows):
                rid = str(sh.cell_value(r, 0)).strip()
                assert rid == roadid, f'{fname} 行{r} roadid 不符: {rid}'
                billdate = str(sh.cell_value(r, 1)).strip()
                gpsorder = int(float(sh.cell_value(r, 2)))
                gpscode = str(sh.cell_value(r, 3)).strip()
                reserve2 = sh.cell_value(r, 12)
                lon, lat = parse_reserve2(reserve2)
                captured = datetime.strptime(billdate, '%Y-%m-%d %H:%M:%S')
                data.append((roadid, gpsorder, captured, lon, lat, gpscode))

            # 校验 seq 连续 1..N
            seqs = sorted(d[1] for d in data)
            assert seqs == list(range(1, len(data) + 1)), f'{fname} gpsorder 不连续'
            data_date = data[0][2].date()

            # 写 meta
            meta = RouteGpsMeta(
                roadid=roadid, roadname=roadname, direction='up',
                data_date=data_date, bus_no=None, bus_plate=None,
                point_count=len(data), segment_count=1, path_length_km=None,
            )
            db.session.add(meta)
            db.session.commit()

            # 写 points
            batch = []
            for roadid_, gpsorder, captured, lon, lat, gpscode in data:
                batch.append(RouteGpsPoint(
                    roadid=roadid_, direction='up', segment_no=1,
                    seq=gpsorder, source_seq=gpsorder,
                    captured_at=captured, lon=lon, lat=lat,
                    gpscode=gpscode, raw_direction='',
                ))
                if len(batch) >= BATCH:
                    db.session.bulk_save_objects(batch)
                    db.session.commit()
                    total += len(batch)
                    batch = []
            if batch:
                db.session.bulk_save_objects(batch)
                db.session.commit()
                total += len(batch)

            print(f'{fname} ({roadname}): {len(data)} 点, data_date={data_date}, seq 1..{len(data)}')

        print(f'总计: {total} 点 (预期 2305)')
        assert total == 2305, f'点数不匹配: {total} != 2305'

    print('导入完成 ✅')


if __name__ == '__main__':
    main()
