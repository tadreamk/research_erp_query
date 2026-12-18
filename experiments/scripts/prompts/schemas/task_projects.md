# `task_projects`

```text
TABLE task_projects  -- One colour-coded project (task group, workstream label) that groups tasks via tasks.project_id; only an organising label for tasks
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique project id
  title varchar(255) NOT NULL  -- Project name
  description text  -- Free-text project description
  color varchar(20) NOT NULL DEFAULT 'indigo'  -- Display colour: 'indigo', 'purple', 'pink', 'red', 'orange', 'yellow', 'green', 'teal', 'sky_blue', 'gray'
  is_active boolean NOT NULL DEFAULT true  -- True = active project; false = deleted (soft delete); tasks keep their project_id
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the project
  updated_at timestamptz  -- When the project was last edited or deleted; NULL = never updated
  updated_by varchar(100)  -- Username of who last edited or deleted the project; NULL = never updated
  PRIMARY KEY (id)
  CHECK ((color IN ('indigo', 'purple', 'pink', 'red', 'orange', 'yellow', 'green', 'teal', 'sky_blue', 'gray')))
```
