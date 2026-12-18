# `templates`

```text
TABLE templates  -- One reusable document template (form), e.g. Payslip, Hourly Payslip, Employment Contract, Handbook Acknowledgement; payslip workflows reference it via template_id
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique id of the template
  title varchar(200) NOT NULL  -- Template name, e.g. 'Payslip', 'Employment Contract'
  description text  -- Description of the template
  category varchar(50) NOT NULL  -- Template category: 'onboarding' (new-hire documents, e.g. handbook acknowledgement), 'contract' (employment contract), 'finance' (payslips)
  fields jsonb NOT NULL DEFAULT '[]'  -- JSON array of form fields, each {title, field_key, data_type} plus optional default_value and section; data_type is 'text', 'textarea', 'date', 'number', 'month' or 'signature'
  is_active boolean NOT NULL DEFAULT true  -- False if the template is retired and no longer offered for new documents
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  updated_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was last updated
  pdf_url varchar(500)  -- Link to a fixed PDF for upload-based templates, or 'upload_only' when the new hire uploads the file; NULL for field-based templates
  PRIMARY KEY (id)
  CHECK ((category IN ('onboarding', 'contract', 'finance')))
```
