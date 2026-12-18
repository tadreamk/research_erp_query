# `onboarding_workflows`

```text
TABLE onboarding_workflows  -- One new hire's onboarding process (new-joiner paperwork such as contract and handbook) run by HR and signed by the CEO
  id uuid NOT NULL DEFAULT gen_random_uuid()  -- Unique id of the onboarding workflow
  talent_email varchar(255) NOT NULL  -- Email of the new hire being onboarded
  talent_username varchar(255) NOT NULL  -- Username of the new hire being onboarded
  hr_username varchar(255) NOT NULL  -- Username of the HR staff running the onboarding
  ceo_username varchar(255) NOT NULL  -- Username of the CEO who signs off the onboarding
  status onboarding_status NOT NULL DEFAULT 'template_selection'  -- Onboarding stage: 'template_selection' (HR picks documents) → 'ceo_confirmation' → 'talent_input' (new hire fills in) → 'hr_review' → 'ceo_signature' → 'completed'. CEO rejection returns to template_selection, HR return to talent_input; 'cancelled' can be reopened
  talent_submitted_at timestamptz  -- When the new hire last submitted their details for HR review; NULL before that or after HR returns the workflow to them
  sent_to_ceo_at timestamptz  -- When HR sent the documents to the CEO for signature (status 'ceo_signature'); cleared if HR returns the workflow to the new hire
  cancel_reason text  -- Reason given when the onboarding was cancelled; NULL unless status is 'cancelled' (cleared on reopen)
  is_active boolean NOT NULL DEFAULT true  -- False if the onboarding workflow was deleted (soft-deleted); different from status 'cancelled'
  created_at timestamptz NOT NULL DEFAULT now()  -- When the row was created
  updated_at timestamptz NOT NULL DEFAULT now()  -- When the row was last updated
  PRIMARY KEY (id)
```
