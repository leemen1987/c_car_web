"""路线方向 GPS 画线数据模型"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
from models import db


class RouteGpsMeta(db.Model):
    __tablename__ = 'route_gps_meta'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    roadid = db.Column(db.String(32), nullable=False)
    roadname = db.Column(db.String(128))
    direction = db.Column(db.String(4), nullable=False)  # up/down
    data_date = db.Column(db.Date)
    bus_no = db.Column(db.String(32))
    bus_plate = db.Column(db.String(32))
    point_count = db.Column(db.Integer, default=0)
    segment_count = db.Column(db.SmallInteger, default=1)
    path_length_km = db.Column(db.Numeric(10, 2))

    __table_args__ = (
        db.UniqueConstraint('roadid', 'direction', name='uq_roadid_dir'),
    )

    def to_dict(self):
        return {
            'roadid': self.roadid,
            'roadname': self.roadname,
            'direction': self.direction,
            'dataDate': self.data_date.isoformat() if self.data_date else None,
            'pointCount': self.point_count,
            'segmentCount': self.segment_count,
        }


class RouteGpsPoint(db.Model):
    __tablename__ = 'route_gps_points'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    roadid = db.Column(db.String(32), nullable=False)
    direction = db.Column(db.String(4), nullable=False)  # up/down
    segment_no = db.Column(db.SmallInteger, nullable=False, default=1)
    seq = db.Column(db.Integer, nullable=False)          # 方向内序号
    source_seq = db.Column(db.Integer, nullable=False)    # 原画线序号
    captured_at = db.Column(db.DateTime, nullable=False)
    lon = db.Column(db.Numeric(10, 6), nullable=False)
    lat = db.Column(db.Numeric(10, 6), nullable=False)
    gpscode = db.Column(db.String(128))
    raw_direction = db.Column(db.String(32))

    __table_args__ = (
        db.UniqueConstraint('roadid', 'direction', 'seq', name='uq_roadid_dir_seq'),
        db.Index('idx_roadid_dir_seg_seq', 'roadid', 'direction', 'segment_no', 'seq'),
    )

    def to_point_dict(self):
        return {
            'seq': self.seq,
            'time': self.captured_at.strftime('%Y-%m-%d %H:%M:%S') if self.captured_at else None,
            'lng': float(self.lon),
            'lat': float(self.lat),
        }
