# `equipment_management`

```text
TABLE equipment_management  -- One company asset or equipment item (laptop, phone, monitor, key, parking spot, furniture or software licence) in the asset register, and who holds it; no soft-delete, retired/lost items stay
  id uuid NOT NULL DEFAULT uuid_generate_v4()  -- Unique asset id
  category varchar(20) NOT NULL  -- Asset type: 'laptop', 'phone', 'monitor', 'key', 'parking_spot', 'furniture', 'software'
  description text NOT NULL  -- Description of the asset, e.g. model name
  serial_number varchar(255)  -- Serial number or identifier (e.g. parking bay code)
  purchase_date date  -- Date the asset was purchased; null if unknown
  warranty_expiry date  -- Date the warranty expires; null if unknown or none
  purchase_price numeric(12,2)  -- Purchase price of the asset; null if unknown
  status varchar(20) NOT NULL DEFAULT 'available'  -- 'available' (unassigned, in stock), 'assigned' (held by an employee), 'in_repair' (being fixed; holder may be kept), 'reserved' (held for a future assignment), 'retired' or 'lost' (out of use, kept as history)
  assigned_username varchar(255)  -- Employee currently holding or using the asset (employees.username, no foreign key); null if unassigned
  assigned_date date  -- Date the asset was given to the current holder; null if unassigned
  license_key text  -- Software licence key (software only; null otherwise)
  total_seats integer  -- Number of licence seats (software only; null otherwise)
  renewal_date date  -- Date the software licence must be renewed (software only; null otherwise)
  created_at timestamptz NOT NULL DEFAULT (now() AT TIME ZONE 'utc')  -- When the row was created
  created_by varchar(100) NOT NULL  -- Username of who created the row
  updated_at timestamptz  -- When the row was last updated; null if never edited
  updated_by varchar(100)  -- Username of who last updated the row; null if never edited
  PRIMARY KEY (id)
  CHECK (((purchase_price IS NULL) OR (purchase_price >= 0)))
  CHECK ((status IN ('available', 'assigned', 'in_repair', 'reserved', 'retired', 'lost')))
  CHECK (((total_seats IS NULL) OR (total_seats > 0)))
```
