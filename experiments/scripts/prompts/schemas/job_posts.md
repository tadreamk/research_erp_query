# `job_posts`

```text
TABLE job_posts  -- One job opening (job ad, vacancy, position) that recruiters draft, publish on the career page, and later close; candidates' submissions are in job_applications
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique id of the job post
  title varchar(200) NOT NULL  -- Job title shown on the posting
  department varchar(100) NOT NULL  -- Department hiring for the role, e.g. 'Finance', 'Information Technology', 'Human Resources', 'Sales & Marketing'
  job_type varchar(20) NOT NULL  -- Employment type: 'full_time', 'part_time', 'contractor', 'intern'
  location varchar(200)  -- Work location as free text
  experience_years integer  -- Minimum years of experience required; 0 means entry level, NULL means not stated
  application_deadline date  -- Last date to apply; NULL means no deadline is set
  content_by_lang jsonb NOT NULL DEFAULT '{}'  -- JSON of posting text per language (keys 'en', 'zh', 'zh-TW'), each {title, slogan, about_us, description, responsibilities, requirements, preferred_qualifications, benefits}; the list items are arrays of strings
  status varchar(20) NOT NULL DEFAULT 'draft'  -- Posting status: 'draft' (saved, not visible to candidates) → 'published' (live on the career page, open for applications) → 'closed' (taken down); a closed post can be republished back to 'published'
  published_at timestamptz  -- When the post was last published (re-stamped on republish); NULL while still a draft
  closed_at timestamptz  -- When the post was closed; NULL if it was never closed or has been republished since
  is_active boolean NOT NULL DEFAULT true  -- False if the job post was deleted (soft-deleted); unrelated to status 'closed'
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  CHECK (((experience_years IS NULL) OR (experience_years >= 0)))
  CHECK ((job_type IN ('full_time', 'part_time', 'contractor', 'intern')))
  CHECK ((status IN ('draft', 'published', 'closed')))
```
