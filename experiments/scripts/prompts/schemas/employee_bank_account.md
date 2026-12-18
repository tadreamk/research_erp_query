# `employee_bank_account`

```text
TABLE employee_bank_account  -- The employee's personal bank account that salary is paid into (payroll / salary account); at most one row per employee
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  username varchar(100) NOT NULL  -- Employee who owns the account (employees.username)
  bank_name varchar(100)  -- Name of the bank, e.g. 'Hang Seng Bank'
  bank_code varchar(10)  -- Hong Kong bank code number, e.g. '024' for Hang Seng Bank
  branch_code varchar(10)  -- Bank branch code, e.g. '388'
  bank_account_number varchar(50)  -- Bank account number
  bank_beneficiary_name varchar(200)  -- Account holder name as registered with the bank
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  UNIQUE (username)
  FOREIGN KEY (username) REFERENCES employees(username)
```
