# `leave_entitlements`

```text
TABLE leave_entitlements  -- Leave allowance (quota) of one leave type for an employee within a date window, usually a year. Remaining balance = amount minus days in approved and pending leave_requests; never decremented here
  id bigint NOT NULL DEFAULT nextval('leave_entitlements_id_seq')  -- Row id
  employee_username varchar(100) NOT NULL  -- Employee this entitlement belongs to (employees.username)
  leave_type varchar(20) NOT NULL  -- Leave type: 'annual', 'remote_work', 'maternal'. 'sick' is capped per month by tenure instead; 'no_pay' and 'swap_off' need no entitlement
  from_date date NOT NULL  -- First day the entitlement window covers
  end_date date NOT NULL  -- Last day the entitlement window covers
  amount numeric(6,2) NOT NULL  -- Number of days entitled in the window, possibly pro-rated
  notes text  -- Free-text note, e.g. 'Annual entitlement 2026'
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  CHECK (end_date >= from_date)
  FOREIGN KEY (employee_username) REFERENCES employees(username)
```
