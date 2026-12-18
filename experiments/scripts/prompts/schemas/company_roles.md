# `company_roles`

```text
TABLE company_roles  -- Assigns a fixed leadership role (CEO, heads of HR, recruitment, IT, finance) to an employee; one active holder per role, one person may hold several. Not job titles (contracts.position) nor feature access (user_whitelist)
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Row id
  username varchar(100) NOT NULL  -- Employee holding the role (employees.username)
  role_title varchar(50) NOT NULL  -- Leadership role: 'ceo' (chief executive), 'head_of_hr', 'head_of_recruitment', 'head_of_it', 'head_of_finance'
  is_active boolean NOT NULL DEFAULT true  -- True for the current holder; false for a past holder whose role was reassigned or revoked (history kept)
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  CHECK ((role_title IN ('ceo', 'head_of_hr', 'head_of_recruitment', 'head_of_it', 'head_of_finance')))
  FOREIGN KEY (username) REFERENCES employees(username)
```
