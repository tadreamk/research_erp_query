# `comment_mentions`

```text
TABLE comment_mentions  -- One @mention (tag) of a user inside a comment (comments); the mentioned user gets a 'comment_mention' notification
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique row id
  comment_id uuid NOT NULL  -- Comment containing the mention (comments.id)
  mentioned_username varchar(100) NOT NULL  -- Username that was @mentioned
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the mention was recorded (when the comment was posted)
  PRIMARY KEY (id)
  UNIQUE (comment_id, mentioned_username)
  FOREIGN KEY (comment_id) REFERENCES comments(id)
```
