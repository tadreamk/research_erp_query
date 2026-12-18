# `task_team_members`

```text
TABLE task_team_members  -- One person on a task (assignee, team member or owner) with their role; each task normally has one 'manager' row (its owner, by default the creator) plus any 'member' rows
  id uuid NOT NULL DEFAULT gen_random_uuid()  -- Unique row id
  task_id uuid NOT NULL  -- Task the person is on (tasks.id)
  task_member_username varchar(100) NOT NULL  -- Username of the task member (employees.username)
  task_role task_role NOT NULL DEFAULT 'member'  -- Person's role on the task: 'manager' = task owner/lead (by default its creator); 'member' = assigned participant
  added_at timestamptz NOT NULL DEFAULT now()  -- When the person was added to the task
  added_by varchar(100) NOT NULL  -- Username of who added the person
  PRIMARY KEY (id)
  FOREIGN KEY (task_id) REFERENCES tasks(id)
```
