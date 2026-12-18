# `tasks`

```text
TABLE tasks  -- One task (to-do, work item, assignment, ticket) with priority, status, dates and an optional project; people on it and their roles are in task_team_members. Deleted tasks are removed outright (no soft delete)
  id uuid NOT NULL DEFAULT gen_random_uuid()  -- Unique task id
  title varchar(500) NOT NULL  -- Task title
  slug varchar(600) NOT NULL  -- URL-friendly unique identifier derived from the title, e.g. 'draft-the-q4-hiring-plan'; tasks created in the app get a random 6-digit suffix
  description text  -- Free-text task description
  priority task_priority NOT NULL DEFAULT 'medium'  -- Task priority, lowest to highest: 'low', 'medium', 'high', 'urgent', 'critical'; 'urgent' and 'critical' count as high priority and trigger alert emails to members
  status task_status NOT NULL DEFAULT 'not_started'  -- Flow: 'not_started' → 'in_queue' (queued, up next) → 'in_progress' → 'completed'; 'blocked' (stuck) and 'request_approval' (awaiting sign-off) are active side states; 'completed'/'cancelled' = done. Any status can be set anytime, including reopening
  active_bot_comment boolean NOT NULL DEFAULT false  -- True if the AI assistant automatically posts a feedback comment (author 'assistant') after members comment on this task; false = no AI replies
  project_id uuid  -- Project grouping this task (task_projects.id); NULL = not in any project
  start_date date NOT NULL DEFAULT CURRENT_DATE  -- Date work on the task starts (defaults to the creation day)
  end_date date  -- Due date (deadline) of the task; NULL = no due date
  created_at timestamptz NOT NULL DEFAULT now()  -- When the row was created
  modified_at timestamptz NOT NULL DEFAULT now()  -- When the task was last changed (any field, including status); there is no separate completion date
  created_by varchar(100) NOT NULL  -- Username of who created the task; the creator is normally the task's 'manager' in task_team_members
  updated_by varchar(100) NOT NULL  -- Username of who last updated the row
  PRIMARY KEY (id)
  UNIQUE (slug)
  CHECK (((end_date IS NULL) OR (end_date >= start_date)))
  FOREIGN KEY (project_id) REFERENCES task_projects(id)
```
