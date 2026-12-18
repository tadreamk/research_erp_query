# `expenses`

```text
TABLE expenses  -- One company expense (cost, bill, spending) recorded by finance and approved by the CEO; may be auto-created from a reimbursement request or payslip, whose linked_expense_id points here
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique id of the expense
  title varchar(255) NOT NULL  -- Short name of the expense; ones created from reimbursements read 'Reimbursement — <name> @<username> — <request title>'
  expense_category_id uuid NOT NULL  -- Category of this expense (expense_categories.id)
  total_value numeric(15,2) NOT NULL  -- Total amount of the expense
  note text  -- Free-text note; for expenses created from a reimbursement it starts 'Reimbursement #<request id>' followed by the reason
  file_urls jsonb NOT NULL DEFAULT '[]'  -- JSON array of attached invoice/receipt file links
  funding_allocation jsonb NOT NULL DEFAULT '[]'  -- JSON array of {funding_source_id, amount} saying which funding sources pay how much; amounts must add up to total_value before it goes to the CEO
  status varchar(20) NOT NULL DEFAULT 'pending'  -- Workflow status: 'pending' (draft, editable) → 'ceo_approval' (awaiting CEO) → 'finished' (CEO approved and marked paid, final); a CEO rejection moves 'ceo_approval' back to 'pending'
  approved_at timestamptz  -- When the CEO approved and marked the expense paid (status 'finished'); NULL otherwise
  approved_by varchar(100)  -- Username of the CEO who approved the expense; NULL until finished
  is_active boolean NOT NULL DEFAULT true  -- False if the row is soft-deleted
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  CHECK ((status IN ('pending', 'ceo_approval', 'finished')))
  FOREIGN KEY (expense_category_id) REFERENCES expense_categories(id)
```
