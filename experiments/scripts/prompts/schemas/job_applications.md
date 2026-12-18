# `job_applications`

```text
TABLE job_applications  -- One applicant's submission (application, CV) to one job post; never changes after insert. A candidate may submit several; hiring progress lives in job_application_workflows
  id uuid NOT NULL DEFAULT gen_random_uuid()  -- Unique id of the application
  job_post_id uuid NOT NULL  -- Job post applied to (job_posts.id)
  username varchar(100) NOT NULL  -- Applicant's login username; same as job_application_workflows.username for this candidate
  family_name varchar(255)  -- Applicant's family (last) name
  given_name varchar(255)  -- Applicant's given (first) name
  email varchar(255) NOT NULL  -- Applicant's email address
  phone varchar(50) NOT NULL  -- Applicant's phone number
  linkedin_url varchar(500)  -- Link to applicant's LinkedIn profile
  portfolio_url varchar(500)  -- Link to applicant's portfolio
  resume_url varchar(500) NOT NULL  -- Link to the uploaded resume file
  cover_letter text NOT NULL  -- Cover letter text
  additional_info text  -- Any extra information the applicant added
  created_at timestamptz NOT NULL DEFAULT now()  -- When the application was submitted
  PRIMARY KEY (id)
  FOREIGN KEY (job_post_id) REFERENCES job_posts(id)
```
