"""Apply versioned migrations, backing up existing SQLite databases first."""
import argparse
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect, text

from app.config import Config
from app.utils.database import ensure_sqlite_directory, sqlite_path_from_uri, sqlite_uri_for_path

LEGACY_COLUMNS = {
    'users': {'id','username','email','password','role','type'},
    'accounts': {'id','user_id','name','balance','status','currency_code','emoji','type','subtitle','note'},
    'transactions': {'id','user_id','amount','date','description','type','category_id','account_id','currency_code'},
    'categories': {'id','user_id','name','desc','emoji','built_in','type'},
    'budgets': {'id','user_id','name','desc','amount_limit','currency_code','period_type','start_date','end_date'},
    'budget_categories': {'id','budget_id','category_id'},
    'planned_expenses': {'id','user_id','title','amount','due_date','category_id','is_required','status','currency_code','created_at'},
    'currencies': {'id','code','name','flag'},
    'exchange_rates': {'id','base_code','target_code','rate','date','source'},
}


def migrate_database(uri):
    if uri.startswith('sqlite:///'):
        uri = sqlite_uri_for_path(sqlite_path_from_uri(uri))
    ensure_sqlite_directory(uri)
    engine = create_engine(uri)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        baseline = bool(tables - {'alembic_version'}) and 'alembic_version' not in tables
        if baseline:
            for table, columns in LEGACY_COLUMNS.items():
                if table not in tables or not columns <= {c['name'] for c in inspector.get_columns(table)}:
                    raise ValueError(f'Legacy schema does not match: {table}. Review the database before stamping it.')
            if 'preferences' in {c['name'] for c in inspector.get_columns('users')}:
                raise ValueError('Unversioned profile schema found. Review before migration; no automatic stamp performed.')
        if 'users' in tables:
            with engine.connect() as connection:
                for column in ('username','email'):
                    # Column names are fixed above, never derived from CLI/user input.
                    duplicates = connection.execute(text(f'SELECT count(*) FROM (SELECT lower({column}) FROM users GROUP BY lower({column}) HAVING count(*) > 1) AS duplicates')).scalar()
                    if duplicates:
                        raise ValueError(f'Case-insensitive {column} conflicts exist. Reconcile them before migration.')
    finally:
        engine.dispose()
    backup = None
    if tables and uri.startswith('sqlite:'):
        path = Path(sqlite_path_from_uri(uri))
        backup = path.with_name(path.name + '.backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(backup)) as target:
            source.backup(target)
    config = AlembicConfig(str(Path(__file__).resolve().parents[2] / 'alembic.ini'))
    config.attributes['database_uri'] = uri
    if baseline:
        command.stamp(config, '0001_legacy')
    command.upgrade(config, 'head')
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', help='SQLAlchemy URL; defaults to configured Ledger database')
    args = parser.parse_args()
    backup = migrate_database(args.database or Config.SQLALCHEMY_DATABASE_URI)
    print('Schema upgraded to the latest revision.')
    if backup:
        print(f'Backup: {backup}')


if __name__ == '__main__':
    main()
