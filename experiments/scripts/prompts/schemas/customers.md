# `customers`

```text
TABLE customers  -- One CRM customer contact (client, lead or account contact: a person at a client or prospect company)
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique customer id
  title varchar(20)  -- Salutation, e.g. 'Mr', 'Ms', 'Dr'
  first_name varchar(100) NOT NULL  -- Contact's given name(s) as written, e.g. 'Tai Man'
  last_name varchar(100) NOT NULL  -- Contact's family name, stored in capitals, e.g. 'CHAN'
  position varchar(100)  -- Contact's job title at their company
  company_name varchar(255)  -- Name of the company the contact works for
  email varchar(255)  -- Contact's email address
  phone varchar(50)  -- Contact's phone number
  address text  -- Postal address
  country varchar(100)  -- Country of the contact, e.g. 'Hong Kong', 'Japan'
  website varchar(255)  -- Company website URL
  linkedin varchar(255)  -- LinkedIn profile URL
  industry varchar(100)  -- Industry of the customer, e.g. 'Logistics', 'Trading', 'Financial Services', 'Retail', 'Healthcare', 'Manufacturing', 'Construction'
  source varchar(100)  -- How the lead was acquired, e.g. 'Referral', 'Conference', 'Inbound', 'Outbound'
  note text  -- Free-text notes about the customer
  is_active boolean NOT NULL DEFAULT true  -- True = current customer record; false = customer deleted (soft-deleted), normally excluded from listings
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated; null if never edited
  updated_by varchar(100)  -- Username of who last updated the row; null if never edited
  PRIMARY KEY (id)
```
