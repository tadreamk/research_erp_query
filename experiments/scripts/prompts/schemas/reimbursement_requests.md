# `reimbursement_requests`

```text
TABLE reimbursement_requests  -- One employee claim to be paid back (refund, expense claim) for a work purchase: manager pre-approval, receipts, finance review, CEO payment; sending it to the CEO creates an expense (linked_expense_id)
  id uuid NOT NULL DEFAULT gen_random_uuid()  -- Unique id of the request
  employee_username varchar(100) NOT NULL  -- Username of the employee claiming the money
  manager_username varchar(100) NOT NULL  -- Username of the employee's direct manager who pre-approves
  approver_username varchar(100)  -- Username of the finance staff who approved or rejected the receipts; NULL until finance reviews them
  ceo_username varchar(100)  -- Username of the CEO who marked the request paid; NULL until paid
  title varchar(80) NOT NULL  -- Short label of the request
  reason text NOT NULL  -- What is being bought and why
  estimated_amount numeric(12,2) NOT NULL  -- Estimated cost given at pre-approval (HKD)
  total_value numeric(12,2)  -- Actual amount claimed after purchase, from receipts (HKD); NULL until receipts are submitted
  expense_category_id uuid  -- Expense category assigned by finance after approving the receipts (expense_categories.id); NULL until assigned
  status reimbursement_status NOT NULL DEFAULT 'pending_pre_approval'  -- Status in order: 'pending_pre_approval', 'pre_approved' (manager OK), 'submitted' (receipts in), 'approved' (finance OK), 'pending_ceo', 'paid', 'confirmed' (employee confirms receipt, final). 'rejected' is final; a CEO rejection sends it back to 'approved' or 'submitted'
  file_urls jsonb NOT NULL DEFAULT '[]'  -- JSON array of uploaded receipt files (links); empty until receipts are submitted
  employee_note text  -- Notes for the employee; rejection reasons are appended as '<stage>: <reason>' (stages 'Pre-approval rejection', 'Finance rejection', 'CEO rejection') separated by '---'; NULL if none
  is_active boolean NOT NULL DEFAULT true  -- False if the row is soft-deleted
  created_at timestamptz NOT NULL DEFAULT now()  -- When the request was created
  updated_at timestamptz NOT NULL DEFAULT now()  -- When the row was last updated
  funding_allocation jsonb NOT NULL DEFAULT '[]'  -- JSON array of {funding_source_id, amount} set by finance saying which funding sources pay how much; amounts must add up to total_value before it goes to the CEO
  linked_expense_id uuid  -- Expense created when finance sent the request to the CEO (expenses.id); NULL before 'pending_ceo'
  PRIMARY KEY (id)
  CHECK (estimated_amount > 0)
  FOREIGN KEY (expense_category_id) REFERENCES expense_categories(id)
  FOREIGN KEY (linked_expense_id) REFERENCES expenses(id)
```
