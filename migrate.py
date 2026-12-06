"""Apply ordered SQL Server migrations using a Microsoft Entra identity."""

import argparse
import hashlib
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

import pyodbc
from azure.core.exceptions import AzureError
from azure.identity import DefaultAzureCredential


MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
MIGRATION_NAME = re.compile(r"^([0-9]{3})_[a-z0-9_]+\.sql$")
SQL_ACCESS_TOKEN = 1256
SQL_SCOPE = "https://database.windows.net/.default"


@dataclass(frozen=True)
class Migration:
    name: str
    checksum: str
    sql: str


def load_migrations(directory: Path) -> list[Migration]:
    migrations = []
    numbers = set()
    for path in sorted(directory.glob("*.sql")):
        match = MIGRATION_NAME.fullmatch(path.name)
        if not match:
            raise ValueError(f"Invalid migration filename: {path.name}")
        number = match.group(1)
        if number in numbers:
            raise ValueError(f"Duplicate migration number: {number}")
        numbers.add(number)
        content = path.read_bytes()
        migrations.append(Migration(path.name, hashlib.sha256(content).hexdigest(), content.decode("utf-8")))
    if not migrations:
        raise ValueError(f"No SQL migrations found in {directory}")
    return migrations


def apply_migrations(connection: pyodbc.Connection, migrations: list[Migration]) -> None:
    cursor = connection.cursor()
    try:
        cursor.execute("SET NOCOUNT ON; SET XACT_ABORT ON;")
        cursor.execute(
            """
            DECLARE @result int;
            EXEC @result = sys.sp_getapplock
                @Resource = N'task_categorisation_migrations',
                @LockMode = 'Exclusive', @LockOwner = 'Session', @LockTimeout = 60000;
            SELECT @result;
            """
        )
        result = cursor.fetchone()[0]
        if result < 0:
            raise RuntimeError(f"Could not acquire migration lock (result {result})")

        cursor.execute(
            """
            IF OBJECT_ID(N'dbo.schema_migrations', N'U') IS NULL
            CREATE TABLE dbo.schema_migrations (
                name varchar(255) NOT NULL PRIMARY KEY,
                checksum char(64) NOT NULL,
                applied_at datetimeoffset NOT NULL DEFAULT SYSDATETIMEOFFSET()
            );
            """
        )
        connection.commit()
        applied = cursor.execute(
            "SELECT name, checksum FROM dbo.schema_migrations ORDER BY name"
        ).fetchall()
        if len(applied) > len(migrations):
            raise ValueError("Database contains migrations missing from the migration directory")
        for row, migration in zip(applied, migrations):
            if row[0] != migration.name or row[1] != migration.checksum:
                raise ValueError(f"Migration history differs at {row[0]}; do not edit or reorder applied migrations")

        for migration in migrations[len(applied):]:
            print(f"Applying {migration.name}")
            cursor.execute(migration.sql)
            cursor.execute(
                "INSERT INTO dbo.schema_migrations (name, checksum) VALUES (?, ?)",
                migration.name,
                migration.checksum,
            )
            connection.commit()
        print("Migrations are up to date.")
    except (pyodbc.Error, ValueError, RuntimeError):
        connection.rollback()
        raise
    finally:
        cursor.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, help="Azure SQL server FQDN")
    parser.add_argument("--database", default="task_categorisation")
    parser.add_argument("--migrations-dir", type=Path, default=MIGRATIONS_DIR, help="Directory with the ordered .sql files")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-zA-Z0-9.-]+", args.server) or not re.fullmatch(r"[a-zA-Z0-9_]+", args.database):
        parser.error("server and database contain invalid characters")

    try:
        migrations = load_migrations(args.migrations_dir.resolve())
        with DefaultAzureCredential() as credential:
            token = credential.get_token(SQL_SCOPE).token.encode("utf-16-le")
        token_struct = struct.pack("<I", len(token)) + token
        connection_string = (
            "Driver={ODBC Driver 18 for SQL Server};"
            f"Server=tcp:{args.server},1433;Database={args.database};"
            "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"
        )
        connection = pyodbc.connect(connection_string, attrs_before={SQL_ACCESS_TOKEN: token_struct})
        try:
            apply_migrations(connection, migrations)
        finally:
            connection.close()
    except (OSError, UnicodeError, pyodbc.Error, AzureError, ValueError, RuntimeError) as error:
        print(f"Migration failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
