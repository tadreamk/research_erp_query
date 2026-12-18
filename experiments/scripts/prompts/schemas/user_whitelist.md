# `user_whitelist`

```text
TABLE user_whitelist  -- Feature-access grant: one row per (user, ERP feature area) the user may operate, e.g. payslip or timesheet admin. Not leadership roles, which are in company_roles
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  erp_endpoint varchar(50) NOT NULL  -- ERP feature area code, kebab-case, e.g. 'payslip', 'leave-management', 'contracts', 'timesheet', 'expense-management', 'employees', 'onboarding'
  username varchar(100) NOT NULL  -- Username granted the feature area (employees.username)
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_by varchar(100)  -- Username of who last updated the row
  updated_at timestamptz  -- When the row was last updated
  is_active boolean NOT NULL DEFAULT true  -- True while the grant is in force; false if it has been revoked
  PRIMARY KEY (id)
```
