# `employee_personal_particular`

```text
TABLE employee_personal_particular  -- Personal particulars (identity and private contact details) of an employee; at most one row per employee. Work email and preferred name are in employees
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  username varchar(100) NOT NULL  -- Employee these details belong to (employees.username)
  family_name_english varchar(100)  -- Family name (surname) in English
  first_name_english varchar(100)  -- Given name in English
  full_name_chinese varchar(200)  -- Full name in Chinese characters
  hkid varchar(20)  -- Hong Kong identity card (HKID) number
  date_of_birth date  -- Date of birth
  gender varchar(20)  -- Gender: 'male', 'female'
  mobile_phone varchar(50)  -- Personal mobile phone number
  personal_email varchar(200)  -- Personal (non-work) email address
  residential_address text  -- Home address
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  UNIQUE (username)
  FOREIGN KEY (username) REFERENCES employees(username)
```
