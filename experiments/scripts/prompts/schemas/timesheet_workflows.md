# `timesheet_workflows`

```text
TABLE timesheet_workflows  -- One timesheet (hours log) for an hourly-paid employee over a period, usually a month: hours entered, manager approves, then paid via an auto-created payslip
  id uuid NOT NULL DEFAULT gen_random_uuid()  -- Row id
  employee_username varchar(100) NOT NULL  -- Employee filling the timesheet (employees.username)
  created_by_username varchar(100) NOT NULL  -- Finance staff member who created the timesheet cycle
  period_start_date date NOT NULL  -- First day of the timesheet period
  period_end_date date NOT NULL  -- Last day of the timesheet period
  period_month varchar(7) NOT NULL  -- Month of the period, format 'YYYY-MM'
  submission_deadline date  -- Optional date by which the employee should submit
  hourly_rate numeric(12,2) NOT NULL  -- Pay per hour, copied from the employee's contract
  status timesheet_status NOT NULL DEFAULT 'pending_entry'  -- Stage: 'pending_entry' (filling hours), 'submitted' (awaiting manager), 'manager_approved', 'paid' (payslip paid), 'confirmed' (employee signed payslip; final). 'rejected' returns to 'pending_entry' once edited
  entries jsonb NOT NULL DEFAULT '[]'  -- JSON array, one per day of the period: {date, hours, remark}; days not worked have hours 0
  weekly_summaries jsonb NOT NULL DEFAULT '[]'  -- JSON array of weekly totals: {week_start, week_end, total_hours}
  total_hours numeric(8,2) NOT NULL DEFAULT 0  -- Total hours worked in the period
  approved_by_username varchar(100)  -- Manager who approved the timesheet; null until approved
  approved_at timestamptz  -- When the manager approved the timesheet; null until approved
  is_active boolean NOT NULL DEFAULT true  -- False if the timesheet was soft-deleted
  created_at timestamptz NOT NULL DEFAULT now()  -- When the row was created
  updated_at timestamptz NOT NULL DEFAULT now()  -- When the row was last updated
  PRIMARY KEY (id)
  CHECK (hourly_rate > 0)
  CHECK (period_end_date >= period_start_date)
```
