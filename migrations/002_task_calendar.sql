-- Link between a task and its Microsoft 365 calendar event (created through Microsoft Graph).
ALTER TABLE dbo.tasks ADD
    duration_minutes int NULL,
    calendar_event_id nvarchar(450) NULL,
    calendar_web_link nvarchar(2000) NULL;

EXEC (N'ALTER TABLE dbo.tasks ADD CONSTRAINT CK_tasks_duration CHECK (duration_minutes IS NULL OR duration_minutes BETWEEN 1 AND 1440)');
