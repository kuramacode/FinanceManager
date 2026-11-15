from alembic import context
from sqlalchemy import create_engine, pool
from app.config import Config
from app.models import db

config = context.config
url = config.attributes.get('database_uri') or Config.SQLALCHEMY_DATABASE_URI
if context.is_offline_mode():
    context.configure(url=url, target_metadata=db.metadata, literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=db.metadata, render_as_batch=True, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
