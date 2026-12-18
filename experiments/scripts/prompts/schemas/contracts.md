# `contracts`

```text
TABLE contracts  -- One employment contract (terms and pay) for an employee; a new contract adds a new row and deactivates the old one, so history is kept; at most one active row per employee
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  username varchar(100) NOT NULL  -- Employee the contract is for (employees.username)
  candidate_title varchar(10)  -- Honorific copied at contract creation: 'Mr', 'Ms'
  candidate_first_name varchar(100)  -- Employee's first name as written on the contract
  candidate_last_name varchar(100)  -- Employee's last name as written on the contract
  address text  -- Employee's address as written on the contract
  position varchar(200)  -- Job title, e.g. 'Software Engineer'
  work_location varchar(200)  -- Place of work, e.g. 'Head Office — Quarry Bay'
  employment_type varchar(50)  -- Employment type: 'Full-time', 'Part-time', 'Contractor', 'Intern'
  start_date date  -- Date this contract takes effect; may be in the future for an upcoming contract
  employment_end_date date  -- Date the contract term ends (expiry date); null if open-ended / permanent
  probation_end_date date  -- Date the probation period ends; null if none recorded
  contract_pay_type varchar(20) NOT NULL DEFAULT 'monthly'  -- How pay is set: 'monthly' (salary) or 'hourly' (rate)
  monthly_salary numeric(12,2)  -- Monthly salary amount (used when pay type is monthly); null for hourly contracts
  hourly_rate numeric(12,2)  -- Pay per hour (used when pay type is hourly); null for monthly contracts; copied onto timesheets
  living_allowance numeric(12,2)  -- Monthly living allowance amount paid on top of salary; null if none
  annual_leave_days integer  -- Annual leave days per year granted by the contract; the usable allowance is held in leave_entitlements
  remote_work_days integer  -- Remote work days granted by the contract
  is_active boolean NOT NULL DEFAULT true  -- True for the employee's current or upcoming contract; false if superseded by a newer contract or deactivated. In force today = active and start_date <= today <= employment_end_date (or null)
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  CHECK ((contract_pay_type IN ('monthly', 'hourly')))
  CHECK (((employment_type IS NULL) OR (employment_type IN ('Full-time', 'Part-time', 'Contractor', 'Intern'))))
  FOREIGN KEY (username) REFERENCES employees(username)
```
