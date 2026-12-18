# `leave_requests`

```text
TABLE leave_requests  -- One leave application (time-off, day-off or work-from-home request) by an employee, approved or rejected by their manager; one request may cover several periods
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  employee_username varchar(100) NOT NULL  -- Employee requesting leave (employees.username)
  manager_username varchar(100) NOT NULL  -- Manager assigned to decide, as at submission (employees.username)
  leave_type varchar(20) NOT NULL  -- Leave type: 'annual', 'sick', 'no_pay' (unpaid), 'maternal' (maternity), 'swap_off' (day swap: weekday off for a weekend day worked), 'remote_work' (work from home)
  leave_periods jsonb NOT NULL  -- JSON array of periods off: {start_date, start_apm, end_date, end_apm}; apm is 'AM'/'PM' half-day
  swap_work_periods jsonb  -- For 'swap_off' only: JSON array of days worked in exchange, same shape; else null
  swap_pair_id uuid  -- Legacy id linking old two-row day swaps; null on new rows
  supporting_document_urls jsonb NOT NULL DEFAULT '[]'  -- JSON array of links to supporting documents (e.g. medical certificate)
  remarks text  -- Employee's free-text remarks
  status varchar(20) NOT NULL DEFAULT 'pending'  -- Decision status: 'pending' (awaiting manager), then final 'approved' or 'rejected'; decided once, never moves back. Rejection reason is in comments
  reviewed_by varchar(100)  -- Username of who approved or rejected; null while pending
  reviewed_at timestamptz  -- When the request was approved or rejected; null while pending
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the request was submitted
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  CHECK ((status IN ('pending', 'approved', 'rejected')))
  FOREIGN KEY (employee_username) REFERENCES employees(username)
  FOREIGN KEY (manager_username) REFERENCES employees(username)
```
