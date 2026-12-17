"""Versioned, user-owned dashboard documents. Widgets are validated JSON children."""
from datetime import datetime
from . import db


class DashboardLayout(db.Model):
    __tablename__ = 'dashboard_layouts'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    preset = db.Column(db.String(32), nullable=False, default='custom')
    schema_version = db.Column(db.Integer, nullable=False, default=1)
    revision = db.Column(db.Integer, nullable=False, default=1)
    widgets = db.Column(db.JSON, nullable=False, default=list)
    filters = db.Column(db.JSON, nullable=False, default=dict)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __mapper_args__ = {'version_id_col': revision}


class DashboardPreferences(db.Model):
    __tablename__ = 'dashboard_preferences'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    # Ownership is checked in the service; no circular FK or cross-user cascade.
    active_layout_id = db.Column(db.Integer)
    default_layout_id = db.Column(db.Integer)
