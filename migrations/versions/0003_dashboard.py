"""Personal dashboard documents and analytics query indexes."""
from alembic import op
import sqlalchemy as sa

revision = '0003_dashboard'
down_revision = '0002_profile'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('dashboard_layouts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('preset', sa.String(32), nullable=False),
        sa.Column('schema_version', sa.Integer(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('widgets', sa.JSON(), nullable=False),
        sa.Column('filters', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False))
    op.create_index('ix_dashboard_layouts_user_id', 'dashboard_layouts', ['user_id'])
    op.create_table('dashboard_preferences',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), primary_key=True),
        sa.Column('active_layout_id', sa.Integer()),
        sa.Column('default_layout_id', sa.Integer()))
    op.create_index('ix_transactions_user_date', 'transactions', ['user_id', 'date'])
    op.create_index('ix_transactions_user_account', 'transactions', ['user_id', 'account_id'])


def downgrade():
    op.drop_index('ix_transactions_user_account', table_name='transactions')
    op.drop_index('ix_transactions_user_date', table_name='transactions')
    op.drop_table('dashboard_preferences')
    op.drop_table('dashboard_layouts')
