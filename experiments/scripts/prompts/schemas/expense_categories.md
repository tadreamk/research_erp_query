# `expense_categories`

```text
TABLE expense_categories  -- One expense category (spending type, e.g. 'Travel & Transport', 'Office Supplies') used to classify expenses and reimbursement requests
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique id of the category
  title varchar(255) NOT NULL  -- Category name (unique)
  description text  -- Description of the category
  is_active boolean NOT NULL DEFAULT true  -- False if the category is retired; kept for historical expenses but not used for new ones
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  UNIQUE (title)
```
