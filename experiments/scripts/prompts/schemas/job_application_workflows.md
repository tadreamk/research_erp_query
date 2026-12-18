# `job_application_workflows`

```text
TABLE job_application_workflows  -- One candidate's hiring process (recruitment pipeline: exercise, interview, final decision) grouping their job_applications via job_application_ids; a candidate has at most one open workflow, and reapplying after a final decision starts a new one
  id uuid NOT NULL DEFAULT gen_random_uuid()  -- Unique id of the workflow
  job_application_ids jsonb NOT NULL DEFAULT '[]'  -- JSON array of linked job_applications.id strings (at least one); applications the candidate submits while this workflow is open are appended
  username varchar(100) NOT NULL  -- Candidate's login username (matches job_applications.username)
  status varchar(50) NOT NULL DEFAULT 'submitted'  -- Hiring stage in order: 'submitted', 'exercise_assigned', 'exercise_submitted', 'exercise_scored', 'interview_proposed', 'interview_confirmed', 'interview_finished'; final outcomes 'accepted' (hired), 'rejected', 'archived' (closed without notice), reachable from any stage
  exercise_github_url varchar(500)  -- GitHub link the candidate submitted for the exercise; NULL until submitted
  exercise_report_url varchar(500)  -- Report link the candidate submitted for the exercise; NULL until submitted
  exercise_score integer  -- Exercise score out of 100; NULL until scored
  exercise_scored_by varchar(100)  -- Username of staff who scored the exercise
  exercise_scored_at timestamptz  -- When the exercise was scored
  interview_slots_proposed jsonb  -- JSON array of proposed interview date-time strings, e.g. '2026-08-07T15:00:00'; NULL until slots are proposed
  interview_slot_final varchar(50)  -- Confirmed interview date-time as ISO text, e.g. '2026-08-07T15:00:00', normally one of the proposed slots; NULL until confirmed
  interview_url varchar(500)  -- Meeting link for the interview; NULL if not given
  interview_score integer  -- Interview score out of 100, given after the interview while status stays 'interview_finished'; NULL until scored
  interview_scored_by varchar(100)  -- Username of staff who scored the interview
  interview_scored_at timestamptz  -- When the interview was scored
  interviewers jsonb  -- JSON array of staff interviewing the candidate, each {name, username}; NULL until the interview is confirmed
  accepted_job_post_id uuid  -- Job post the candidate was hired for, one they applied to (job_posts.id); NULL unless status is 'accepted'
  bookmark boolean NOT NULL DEFAULT false  -- True if staff starred (shortlisted) this candidate; does not affect the status
  final_decision_by varchar(100)  -- Username of who made the accept/reject/archive decision; NULL while the workflow is open
  final_decision_at timestamptz  -- When the final accept/reject/archive decision was made; NULL while the workflow is open
  rejection_reason text  -- Reason given when the candidate was rejected (required for 'rejected'); NULL otherwise
  created_at timestamptz NOT NULL DEFAULT now()  -- When the workflow was created, i.e. when the candidate's first application in it was submitted
  updated_at timestamptz NOT NULL DEFAULT now()  -- When the row was last updated
  PRIMARY KEY (id)
  FOREIGN KEY (accepted_job_post_id) REFERENCES job_posts(id)
```
