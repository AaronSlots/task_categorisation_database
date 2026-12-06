import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

import pyodbc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from migrate import MIGRATIONS_DIR, Migration, apply_migrations, load_migrations


class MigrationFilesTest(unittest.TestCase):
    def test_invalid_and_duplicate_migration_names_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "bad.sql").write_text("SELECT 1", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid migration filename"):
                load_migrations(path)
            (path / "bad.sql").unlink()
            (path / "001_first.sql").write_text("SELECT 1", encoding="utf-8")
            (path / "001_second.sql").write_text("SELECT 2", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate migration number"):
                load_migrations(path)


@unittest.skipUnless(os.environ.get("TASKCAT_TEST_SQL_CONNECTION"), "Requires a disposable empty SQL Server database")
class SqlIntegrationTest(unittest.TestCase):
    def test_schema_and_migration_history(self):
        connection = pyodbc.connect(os.environ["TASKCAT_TEST_SQL_CONNECTION"])
        migrations = load_migrations(MIGRATIONS_DIR)
        try:
            cursor = connection.cursor()
            if cursor.execute("SELECT OBJECT_ID(N'dbo.schema_migrations', N'U')").fetchone()[0] is not None:
                self.fail("Integration tests require a new, empty disposable database")
            apply_migrations(connection, migrations)
            apply_migrations(connection, migrations)
            competing = pyodbc.connect(os.environ["TASKCAT_TEST_SQL_CONNECTION"])
            try:
                lock_result = competing.cursor().execute(
                    """
                    SET NOCOUNT ON;
                    DECLARE @result int;
                    EXEC @result = sys.sp_getapplock @Resource = N'task_categorisation_migrations',
                        @LockMode = 'Exclusive', @LockOwner = 'Session', @LockTimeout = 0;
                    SELECT @result;
                    """
                ).fetchone()[0]
                self.assertEqual(lock_result, -1)
            finally:
                competing.close()

            user, other_user = str(uuid.uuid4()), str(uuid.uuid4())
            role, goal, task = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
            cursor.execute("INSERT dbo.roles (user_id,id,name,priority) VALUES (?,?,?,?)", user, role, "Parent", 1)
            cursor.execute(
                "INSERT dbo.goals (user_id,id,role_id,title,status) VALUES (?,?,?,?,?)",
                user, goal, role, "Goal", "active",
            )
            cursor.execute(
                "INSERT dbo.tasks (user_id,id,goal_id,title,is_urgent,is_important,status) VALUES (?,?,?,?,?,?,?)",
                user, task, goal, "Task", 1, 0, "todo",
            )
            connection.commit()

            with self.assertRaises(pyodbc.IntegrityError):
                cursor.execute(
                    "INSERT dbo.goals (user_id,id,role_id,title,status) VALUES (?,?,?,?,?)",
                    other_user, str(uuid.uuid4()), role, "Cross-user", "active",
                )
            connection.rollback()
            with self.assertRaises(pyodbc.IntegrityError):
                cursor.execute(
                    "INSERT dbo.goals (user_id,id,role_id,title,status) VALUES (?,?,?,?,?)",
                    user, str(uuid.uuid4()), None, "Missing role", "active",
                )
            connection.rollback()
            with self.assertRaises(pyodbc.IntegrityError):
                cursor.execute(
                    "INSERT dbo.tasks (user_id,id,goal_id,title,is_urgent,is_important,status) VALUES (?,?,?,?,?,?,?)",
                    other_user, str(uuid.uuid4()), goal, "Cross-user", 0, 0, "todo",
                )
            connection.rollback()

            cursor.execute("UPDATE dbo.roles SET deleted_at=SYSDATETIMEOFFSET() WHERE user_id=? AND id=?", user, role)
            cursor.execute("UPDATE dbo.goals SET deleted_at=SYSDATETIMEOFFSET() WHERE user_id=? AND id=?", user, goal)
            connection.commit()
            self.assertEqual(cursor.execute("SELECT COUNT(*) FROM dbo.tasks WHERE user_id=? AND id=?", user, task).fetchone()[0], 1)

            changed = [Migration(migrations[0].name, "0" * 64, migrations[0].sql)]
            with self.assertRaisesRegex(ValueError, "Migration history differs"):
                apply_migrations(connection, changed)

            failing = Migration(
                "002_failure.sql", "1" * 64,
                "CREATE TABLE dbo.should_rollback (id int); EXEC(N'INSERT dbo.no_such_table VALUES (1)');",
            )
            with self.assertRaises(pyodbc.Error):
                apply_migrations(connection, [*migrations, failing])
            self.assertIsNone(cursor.execute("SELECT OBJECT_ID(N'dbo.should_rollback', N'U')").fetchone()[0])
            self.assertEqual(cursor.execute("SELECT COUNT(*) FROM dbo.schema_migrations").fetchone()[0], 1)
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
