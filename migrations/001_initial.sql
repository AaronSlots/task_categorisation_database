CREATE TABLE dbo.roles (
    user_id uniqueidentifier NOT NULL,
    id uniqueidentifier NOT NULL,
    name nvarchar(200) NOT NULL,
    priority int NOT NULL,
    deleted_at datetimeoffset NULL,
    CONSTRAINT PK_roles PRIMARY KEY (user_id, id),
    CONSTRAINT CK_roles_name CHECK (LEN(name) > 0),
    CONSTRAINT CK_roles_priority CHECK (priority >= 1)
);

CREATE TABLE dbo.goals (
    user_id uniqueidentifier NOT NULL,
    id uniqueidentifier NOT NULL,
    role_id uniqueidentifier NOT NULL,
    title nvarchar(200) NOT NULL,
    status varchar(20) COLLATE Latin1_General_100_BIN2 NOT NULL,
    target_date datetimeoffset NULL,
    deleted_at datetimeoffset NULL,
    CONSTRAINT PK_goals PRIMARY KEY (user_id, id),
    CONSTRAINT FK_goals_roles FOREIGN KEY (user_id, role_id)
        REFERENCES dbo.roles (user_id, id),
    CONSTRAINT CK_goals_title CHECK (LEN(title) > 0),
    CONSTRAINT CK_goals_status CHECK (status IN ('active', 'completed', 'archived'))
);

CREATE INDEX IX_goals_user_role ON dbo.goals (user_id, role_id);

CREATE TABLE dbo.tasks (
    user_id uniqueidentifier NOT NULL,
    id uniqueidentifier NOT NULL,
    goal_id uniqueidentifier NULL,
    title nvarchar(200) NOT NULL,
    is_urgent bit NOT NULL,
    is_important bit NOT NULL,
    status varchar(20) COLLATE Latin1_General_100_BIN2 NOT NULL,
    scheduled_at datetimeoffset NULL,
    due_at datetimeoffset NULL,
    -- Length of the scheduled slot, used for the calendar event.
    duration_minutes int NULL,
    -- Link to the Microsoft 365 calendar event created through Microsoft Graph.
    calendar_event_id nvarchar(450) NULL,
    calendar_web_link nvarchar(2000) NULL,
    -- When the schedule last changed (API or calendar); calendar sync lets the most recent change win.
    schedule_modified_at datetimeoffset NULL,
    deleted_at datetimeoffset NULL,
    CONSTRAINT PK_tasks PRIMARY KEY (user_id, id),
    CONSTRAINT FK_tasks_goals FOREIGN KEY (user_id, goal_id)
        REFERENCES dbo.goals (user_id, id),
    CONSTRAINT CK_tasks_title CHECK (LEN(title) > 0),
    CONSTRAINT CK_tasks_status CHECK (status IN ('todo', 'in_progress', 'done')),
    CONSTRAINT CK_tasks_duration CHECK (duration_minutes IS NULL OR duration_minutes BETWEEN 1 AND 1440)
);

CREATE INDEX IX_tasks_user_goal ON dbo.tasks (user_id, goal_id);
