# `notifications`

```text
TABLE notifications  -- One in-app notification (alert) about a record (entity_type + entity_id), shared by all its recipients; per-person read/dismissed state is in notification_recipients. Emails are separate
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique notification id
  notification_type varchar(50) NOT NULL  -- Event code '<feature>_<event>', e.g. 'comment_mention', 'task_created', 'task_status_changed', 'leave_submitted', 'expense_approved', 'equipment_assigned', 'onboarding_cancelled'
  entity_type varchar(50) NOT NULL  -- Kind of record the notification is about, e.g. 'task', 'expense', 'leave_request', 'equipment', 'onboarding_workflow', 'job_application_workflow'
  entity_id uuid NOT NULL  -- Id of the record in the table named by entity_type (no foreign key)
  title varchar(255) NOT NULL  -- Notification headline
  message text  -- Optional longer notification text
  extra_data jsonb NOT NULL DEFAULT '{}'  -- JSON object of type-specific details, e.g. {"task_title": ..., "task_slug": ..., "url": "/tasks/..."} or {"new_status": ...}; often {}
  created_by varchar(100)  -- Username of who triggered the notification (the actor); NULL for system events
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the notification was created
  PRIMARY KEY (id)
```
