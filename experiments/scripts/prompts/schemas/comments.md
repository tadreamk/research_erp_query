# `comments`

```text
TABLE comments  -- One comment (remark, reply, discussion post) on any record, identified by entity_type + entity_id; AI assistant feedback comments on tasks have author_username 'assistant'
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique comment id
  entity_type varchar(50) NOT NULL  -- Kind of record commented on: 'task', 'expense', 'leave_request', 'reimbursement', 'job_application_workflow'
  entity_id uuid NOT NULL  -- Id of the commented record in the table named by entity_type (no foreign key), e.g. a tasks.id when entity_type = 'task'
  content text NOT NULL  -- Comment text
  author_username varchar(100) NOT NULL  -- Username of the comment author; 'assistant' for AI-generated feedback comments on tasks
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the comment was posted
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_by varchar(100)  -- Username of who last edited or deleted the comment; NULL = never edited
  updated_at timestamptz  -- When the comment was last edited or deleted; NULL = never edited
  is_active boolean NOT NULL DEFAULT true  -- True = visible comment; false = deleted (soft delete), with updated_at/updated_by marking the deletion
  file_urls jsonb NOT NULL DEFAULT '[]'  -- JSON array of attachment URL strings, e.g. ["https://.../screenshot.png"]; [] = no attachments
  PRIMARY KEY (id)
```
