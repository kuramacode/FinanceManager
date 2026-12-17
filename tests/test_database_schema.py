import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect, text

from app import create_app
from app.models import db
from app.utils.database import sqlite_uri_for_path
from app.utils.schema import DatabaseSchemaError


class DatabaseSchemaTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def database(self, name, revision):
        path = Path(self.directory.name) / name
        uri = sqlite_uri_for_path(path)
        config = AlembicConfig(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
        config.attributes['database_uri'] = uri
        command.upgrade(config, revision)
        return path, uri

    def test_legacy_database_fails_at_startup_with_exact_migration_command(self):
        path, uri = self.database('legacy.db', '0001_legacy')
        with self.assertRaises(DatabaseSchemaError) as failure:
            create_app({'SQLALCHEMY_DATABASE_URI': uri})
        message = str(failure.exception)
        self.assertIn(str(path), message)
        self.assertIn('users.first_name', message)
        self.assertIn(f'python -m app.utils.migrate --database "{uri}"', message)
        engine = create_engine(uri)
        try:
            self.assertNotIn('first_name', {column['name'] for column in inspect(engine).get_columns('users')})
            with engine.connect() as connection:
                self.assertEqual(connection.execute(text('SELECT version_num FROM alembic_version')).scalar(), '0001_legacy')
        finally:
            engine.dispose()

    def test_demo_override_is_checked_even_when_main_database_is_current(self):
        _, main_uri = self.database('main.db', 'head')
        demo_path, demo_uri = self.database('demo.db', '0001_legacy')
        with patch('app.config.Config.SQLALCHEMY_DATABASE_URI', main_uri):
            with self.assertRaises(DatabaseSchemaError) as failure:
                create_app({'SQLALCHEMY_DATABASE_URI': demo_uri})
        self.assertIn(str(demo_path), str(failure.exception))
        self.assertNotIn(main_uri, str(failure.exception))

    def test_migrated_database_serves_registration_and_login(self):
        _, uri = self.database('current.db', 'head')
        app = create_app({'SQLALCHEMY_DATABASE_URI': uri, 'SECRET_KEY': 'schema-test-only'})
        try:
            client = app.test_client()
            self.assertEqual(client.get('/register').status_code, 200)
            self.assertEqual(client.get('/login').status_code, 200)
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()

    def test_missing_database_does_not_silently_create_an_unversioned_schema(self):
        path = Path(self.directory.name) / 'new.db'
        with self.assertRaises(DatabaseSchemaError) as failure:
            create_app({'SQLALCHEMY_DATABASE_URI': sqlite_uri_for_path(path)})
        self.assertIn('users (table)', str(failure.exception))
        engine = create_engine(sqlite_uri_for_path(path))
        try:
            self.assertEqual(inspect(engine).get_table_names(), [])
        finally:
            engine.dispose()


if __name__ == '__main__':
    unittest.main()
