# `employees`

```text
TABLE employees  -- One row per staff member (employee, colleague, team member); username is the identity key other tables reference. Hired candidates appear here only once onboarding promotes them on their first day
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  username varchar(100) NOT NULL  -- Unique login name of the employee; referenced by most other tables
  work_email varchar(200) NOT NULL  -- Company email address
  preferred_name varchar(100) NOT NULL  -- Name the employee goes by (display name), written family name in capitals first, then given names, then any English name, e.g. 'WONG Tai Man Peter'; legal English and Chinese names are in employee_personal_particular
  manager_username varchar(100)  -- Username of the employee's direct manager / line manager / supervisor (employees.username); null if they report to no one (the CEO)
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_by varchar(100)  -- Username of who last updated the row
  updated_at timestamptz  -- When the row was last updated
  is_active boolean NOT NULL DEFAULT true  -- True for a current employee; false if deactivated (no longer current staff); the row is kept and can be reactivated
  PRIMARY KEY (id)
  UNIQUE (username)
  UNIQUE (work_email)
  FOREIGN KEY (manager_username) REFERENCES employees(username)
```
