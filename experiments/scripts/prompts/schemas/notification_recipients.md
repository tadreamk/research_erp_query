# `notification_recipients`

```text
TABLE notification_recipients  -- One recipient of a notification (notifications), with their own read/dismissed state; one notification can have many recipient rows
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique row id
  notification_id uuid NOT NULL  -- Notification received (notifications.id)
  username varchar(100) NOT NULL  -- Username of the recipient
  is_read boolean NOT NULL DEFAULT false  -- True once the recipient has read it; false = unread. Can be set back to unread, which clears read_at
  read_at timestamptz  -- When the recipient marked it read; NULL = unread
  is_dismissed boolean NOT NULL DEFAULT false  -- True if the recipient dismissed (removed) it from their notification list; independent of is_read, other recipients unaffected
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the notification was delivered to this recipient
  PRIMARY KEY (id)
  UNIQUE (notification_id, username)
  FOREIGN KEY (notification_id) REFERENCES notifications(id)
```
