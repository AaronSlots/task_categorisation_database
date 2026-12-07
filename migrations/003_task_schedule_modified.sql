-- When the schedule (scheduled_at / duration) last changed, either through the API or pulled from the calendar.
-- Calendar sync compares it with the event's last modification so the most recent change wins.
-- NULL (rows from before this column) counts as oldest, so the calendar wins.
ALTER TABLE dbo.tasks ADD schedule_modified_at datetimeoffset NULL;
