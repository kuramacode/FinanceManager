"""Read-only startup validation against the database the ORM actually uses."""
from pathlib import Path

from sqlalchemy import inspect

from app.models import db
from app.utils.database import sqlite_uri_for_path


class DatabaseSchemaError(RuntimeError):
    pass


def require_current_schema(engine):
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    missing = []
    for table in db.metadata.sorted_tables:
        if table.name not in tables:
            missing.append(table.name + ' (table)')
            continue
        columns = {column['name'] for column in inspector.get_columns(table.name)}
        missing.extend(f'{table.name}.{column.name}' for column in table.columns if column.name not in columns)
    if not missing:
        return

    command = 'python -m app.utils.migrate'
    if engine.dialect.name == 'sqlite' and engine.url.database not in (None, '', ':memory:'):
        path = Path(engine.url.database).resolve()
        database = str(path)
        command += f' --database "{sqlite_uri_for_path(path)}"'
    else:
        # Never include connection credentials in diagnostics.
        database = f'the configured {engine.dialect.name} database'
    raise DatabaseSchemaError(
        f'Ledger database schema is out of date: {database}\n'
        f'Missing: {", ".join(missing)}\n'
        f'Apply the versioned migrations before starting Ledger:\n{command}\n'
        'Then restart the server or the current debugger session.'
    )
