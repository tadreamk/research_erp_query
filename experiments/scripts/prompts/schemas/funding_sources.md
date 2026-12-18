# `funding_sources`

```text
TABLE funding_sources  -- One approved pot of money the company can spend (grant, sponsorship, budget, donation, investment); expenses draw on it via funding_allocation
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique id of the funding source
  source_name varchar(255) NOT NULL  -- Name of the funding source (unique)
  funding_type varchar(20) NOT NULL  -- Type: 'government', 'corporate', 'internal', 'donation', 'investment'
  provider varchar(255) NOT NULL  -- Organisation providing the money
  reference_no varchar(100)  -- Provider's reference or grant number
  description text  -- Description of the funding source
  total_approved numeric(15,2) NOT NULL  -- Total amount the provider approved (awarded) for this source
  start_date date NOT NULL  -- Start of the funding period
  end_date date  -- End of the funding period; NULL means open-ended
  status varchar(20) NOT NULL DEFAULT 'active'  -- Status: 'pending' (registered, not yet confirmed by the funder), 'active' (confirmed, can be spent), 'completed' (period ended or money used up); can be edited between values
  is_active boolean NOT NULL DEFAULT true  -- False if the row is soft-deleted
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated
  updated_by varchar(100)  -- Username of who last updated the row
  PRIMARY KEY (id)
  UNIQUE (source_name)
  CHECK (((end_date IS NULL) OR (end_date >= start_date)))
  CHECK ((funding_type IN ('government', 'corporate', 'internal', 'donation', 'investment')))
  CHECK ((status IN ('pending', 'active', 'completed')))
  CHECK (total_approved >= 0)
```
