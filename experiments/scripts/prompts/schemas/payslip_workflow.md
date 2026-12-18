# `payslip_workflow`

```text
TABLE payslip_workflow  -- One month's payslip (salary slip) for one employee: finance prepares, CEO approves payment, employee signs. One active per employee per month; hourly payslips are generated from an approved timesheet
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  employee_username varchar(100) NOT NULL  -- Employee being paid (employees.username)
  template_id uuid NOT NULL  -- Payslip document template used (templates.id)
  payroll_month varchar(7) NOT NULL  -- Month the pay is for, format 'YYYY-MM'
  status varchar(20) NOT NULL DEFAULT 'pending_payment'  -- Stage in order: 'pending_payment' (finance preparing), 'ceo_approval' (awaiting CEO payment approval), 'employee_signature' (paid, awaiting sign-off), 'completed' (final). CEO rejection or employee decline returns it to 'pending_payment'
  field_values jsonb NOT NULL DEFAULT '{}'  -- JSON payslip snapshot, e.g. pay_period, employee_name, salary_amount, allowances, MPF, net pay, acceptance_date; hourly payslips add hourly_rate and total_hours
  linked_expense_id uuid  -- Expense record for paying this salary (expenses.id); the CEO paying it moves the payslip to 'employee_signature'; null if none
  signature_base64 text  -- Employee's signature image, base64-encoded
  signed_at timestamptz  -- When the employee signed (accepted) the payslip; null until signed
  onedrive_url_employee text  -- Link to the signed payslip PDF in the employee's OneDrive folder
  onedrive_url_admin text  -- Link to the signed payslip PDF in the admin OneDrive folder
  is_active boolean NOT NULL DEFAULT true  -- False if the payslip was cancelled before submission (soft-deleted); a new payslip for the same month may then exist
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  timesheet_workflow_id uuid  -- Timesheet this payslip pays, for hourly staff (timesheet_workflows.id); null for monthly-salary payslips
  PRIMARY KEY (id)
  CHECK ((payroll_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'))
  CHECK ((status IN ('pending_payment', 'ceo_approval', 'employee_signature', 'completed')))
  FOREIGN KEY (employee_username) REFERENCES employees(username)
  FOREIGN KEY (linked_expense_id) REFERENCES expenses(id)
  FOREIGN KEY (template_id) REFERENCES templates(id)
  FOREIGN KEY (timesheet_workflow_id) REFERENCES timesheet_workflows(id)
```
