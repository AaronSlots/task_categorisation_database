# Database project

The database is Azure SQL Database. [001_initial.sql](migrations/001_initial.sql) creates:

- `roles`: user-owned roles with a positive priority; a lower number is a higher priority.
- `goals`: each goal belongs to exactly one role of the same user. A role can have many goals.
- `tasks`: optionally linked to a goal of the same user. The urgency and importance flags identify the quadrant.

Each table uses a composite `(user_id, id)` primary key of GUIDs. Composite foreign keys reject references to another user. This prepares the schema for possible future sharding, but **does not distribute data or authorize users**. The API must authenticate users and scope every query to the authenticated user; access to the database alone is not tenant isolation. Azure SQL sharding requires separate databases, routing and a data-migration strategy.

All three tables have a nullable `deleted_at` timestamp. Soft-delete by setting it; only the selected record changes. Related records and references remain, including references to soft-deleted records. The API must filter deleted records and decide how to display their retained references. Physical deletes of referenced roles or goals are blocked by foreign keys; soft deletion is not automatically enforced by the database.

[002_task_calendar.sql](migrations/002_task_calendar.sql) adds `duration_minutes`, `calendar_event_id` and `calendar_web_link` to `tasks`.

[003_task_schedule_modified.sql](migrations/003_task_schedule_modified.sql) adds ``schedule_modified_at`` for last-writer-wins calendar sync.

## Run migrations

Deploy the [infrastructure](../infrastructure/README.md) first. Use a machine with private network and DNS access to the SQL private endpoint, Python, [Microsoft ODBC Driver 18 for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server), and an Entra identity authorized to create tables and indexes. An Entra SQL administrator can run the initial migration; use a separate least-privilege migration identity for automation. Azure resource permissions alone do not grant database access.

In PowerShell, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r database\requirements.txt
az login
.\.venv\Scripts\python database\migrate.py --server '<sql-server>.database.windows.net'
```

Use the `sqlServerFqdn` deployment output. The runner uses `DefaultAzureCredential` and the public Azure SQL token audience; locally it can use Azure CLI credentials, while automation can use a managed identity. It verifies TLS certificates and does not accept a SQL password. If the test database has exhausted its free monthly allowance, it remains paused until the next month. An idle database can return an unavailable error on the first connection while it resumes; retry the command after it resumes.

The runner acquires an exclusive SQL session application lock, verifies the ordered SHA-256 migration history in `dbo.schema_migrations`, and applies each pending SQL file and its history entry in one transaction. A failure rolls back the current migration and is reported; earlier migrations remain applied. Do not edit, remove or reorder applied files. Add a new file named `002_description.sql`, `003_description.sql`, etc. Migration files must be UTF-8 T-SQL batches, without `GO` separators or explicit transaction control, and must support transactional execution. The lock is held until the runner closes its connection.

## Function App access

The template supplies the Function identity and SQL connection settings, but does not grant SQL data-plane permissions. After the migration, an Entra SQL administrator connected to `task_categorisation` must create the managed identity as a database user and grant the necessary table access. Replace the placeholder with the `functionIdentityName` output (escape any `]` as `]]`):

```sql
CREATE USER [<function-identity-name>] FROM EXTERNAL PROVIDER;
GRANT SELECT, INSERT, UPDATE ON dbo.roles TO [<function-identity-name>];
GRANT SELECT, INSERT, UPDATE ON dbo.goals TO [<function-identity-name>];
GRANT SELECT, INSERT, UPDATE ON dbo.tasks TO [<function-identity-name>];
```

Creating Entra principals may require Microsoft Graph permissions for the SQL server identity, depending on the administrator identity. See [Microsoft Entra service principals with Azure SQL](https://learn.microsoft.com/azure/azure-sql/database/authentication-aad-service-principal). Do not grant the application migration or administrator privileges. The [API](../api/README.md) obtains its SQL access token using the configured managed identity. It never deletes rows (deletes are soft), so `DELETE` is not granted.

## Tests

Run `python -m unittest discover -s database\tests`. To run the SQL integration test too, set `TASKCAT_TEST_SQL_CONNECTION` to an ODBC connection string for a **new, empty, disposable SQL Server database**; the test creates tables and data in it and does not clean them up. Never point it at an existing environment.
