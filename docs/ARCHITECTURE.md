# A3-Tex.AI — how it is built

A Frappe/ERPNext v15 app for a textile and garment shop. ERPNext keeps the
ledgers; this is the shop's way of working with them.

## The shape of it

```
a3_tex_catalogue/   Tex Fabric Type · Tex Season · Tex Size Chart (+ rows)
a3_tex_counter/     Tex Counter Closing (+ detail) · Tex Cash Denomination
a3_tex_retail/      Tex Held Bill · Tex Return Reason · Tex Sales Session (+ item)
a3_tex_purchase/    Tex Purchase Return (+ item)
a3_tex_inventory/   stock reports
a3_tex_operations/  Tex Branch Profile · A3 Tex Settings
a3_tex_dashboard/   number cards, charts, the one desk workspace

www/tex/            the shop app (/tex/*) — shells only
www/texmobile/      the floor app for salespeople's tablets (/texmobile/*) — shells only
api/                whitelisted endpoints, one module per screen (the floor's is floor.py)
setup/              installers, re-run on every migrate
utils/              branch · permissions · naming · barcode
overrides/          hooks on ERPNext doctypes
templates/          print formats
public/css | js/    a3_tex.css — this app's own kit, no shared assets; texmobile.css on top
```

Fifteen doctypes of our own. Everything else — Item, Customer, Supplier, Sales
Invoice, Purchase Order/Receipt/Invoice, Stock Entry, Bin, Stock Ledger Entry,
POS Profile, POS Opening Entry, Journal Entry — is ERPNext's, used as-is.

## Decisions worth knowing before changing anything

### A counter is a POS Profile

One per physical till. It already carries the warehouse, the price list, the
payment methods it accepts, the accounts, and — in `applicable_for_users` — who
may stand at it. Six `tex_` fields finish the job. A `Tex Counter` doctype would
have meant permissioning, scoping and reporting on a parallel copy of all of it.

**A counter is never named by the browser.** Signing in binds nothing. The
cashier picks a till on `/tex/counter`, and from then on it is derived
server-side from the one open session for the signed-in user. `open_session` is
the only endpoint that accepts a `pos_profile`.

### The till opens with ERPNext's document and closes with ours

`POS Opening Entry` is reused unchanged — its `validate()` reads no invoice
table; it is a plain "this till is open" record with per-mode floats and a
status machine.

`POS Closing Entry` **cannot** be used, and it is worth saying why because
reaching for it is the obvious move:

- its `pos_transactions` child table is `POS Invoice Reference`, whose
  `pos_invoice` field is a required Link to **POS Invoice**. The counter makes
  `Sales Invoice` records. Those cannot go in that table.
- `validate_pos_invoices()` SQL-reads `tabPOS Invoice`; `on_submit` runs
  `consolidate_pos_invoices`.
- it posts no Journal Entry for a variance at all.

So `Tex Counter Closing` is ours. The handshake is that
`POS Opening Entry.pos_closing_entry` is a **`Data`** field, and
`status_updater.py` only tests it for truthiness — writing our name into it
closes the session through ERPNext's own state machine. No core patch.

### A bill is a Sales Invoice, not a POS Invoice

`POSInvoice.on_submit` does loyalty, status and serial/batch bundles and never
posts GL or stock — those land only when the day-close merges them. In a cloth
shop that means the shelf is a day stale and a four-o'clock return looks up a
bill with no ledger behind it.

### Garments are variants; fabric is flat

| `tex_item_kind` | Model |
|---|---|
| Garment, Made-up | ERPNext template + variants on `Tex Size` × `Tex Colour` |
| Fabric | flat item per design and shade, `stock_uom = Meter`, batched by dye lot |
| Accessory, Service | flat item |

Search returns **styles, never variants** — one tile per shirt — and the size ×
colour grid picks the SKU. `tex_size` and `tex_colour` are read-only cached
columns on Item, written by `overrides/item.py` from the variant's own attribute
rows, so a report can group by size without joining a child table across tens of
thousands of items. They are a cache, not a second source of truth.

### The textile GST slab is seed data, not code

Apparel is 5% at or below Rs 1,000 a piece and 12% above. ERPNext ships the
entire mechanism — `Item Tax.minimum_net_rate` / `maximum_net_rate`, selection
by `base_net_rate`, and an ancestor walk up the Item Group tree — and none of
the data. `setup/tax.py` writes ~120 lines of seed and no tax computation.

Three things it gets right on purpose:

- **Disjoint bands with `valid_from` on every row.** `get_item_details.py:762`
  sorts with `key=lambda i: i.valid_from or tax.maximum_net_rate`, where `tax`
  is a leaked loop variable. Dated rows make the sort deterministic.
- A flat rate is the zero-ceiling row; `is_within_valid_range` treats a zero
  maximum as "always matches".
- `Item Tax Template.gst_rate` must be twice the intra-state account rate or
  india_compliance refuses the template.

**Print the tax breakup from `item_wise_tax_detail`, never from the tax row.**
india_compliance turns off `add_taxes_from_item_tax_template`, so on a mixed
5%/12% bill the document's tax row says one rate while charging another per
line. `print_helpers.tex_rate_summary()` exists for exactly this.

### Barcodes

`frappe.utils.get_barcode` **does not exist** in this Frappe. A3 Retail's helper
falls back to a QR code, silently, always. `utils/barcode.py` calls
`python-barcode` directly and logs if it ever cannot.

`Item Barcode.barcode_type` is left blank: its options are the EAN family and
none is CODE-128. Blank still gets global uniqueness without a check-digit rule
that would reject a shop's own codes.

### Returns are built by ERPNext

`make_return_doc` gives `is_return`, `return_against`, per-row quantities already
net of everything returned before, negated payments and taxes. This app trims
rows, picks a warehouse and settles the money. **Never hand-build a return** —
the netting alone is three joins and a precision rule.

One direction to keep straight: a sales invoice sits as a *debit* on the
receivable, so an exchange knock-off **credits** it. Getting that backwards does
not error; it doubles what the customer appears to owe.

### The desk page is for two roles only

`setup/dashboards.py` builds six number cards, three charts and one workspace at
`/app/a3-tex`. Counter staff never see it — their accounts are Website Users and
`/tex` is the whole of their world, which is the point of the app. It is for
**A3 Tex Admin** and **Tex Accounts**, who audit rather than sell.

Two details that cost an hour each:

- A Number Card's filters are a **stored** list, so a card reading "Sold today"
  freezes on the day it was built. `refresh_today` is on the daily scheduler.
- A Workspace shortcut's `doc_view` is for **DocType** shortcuts only, and
  "Report" is not among its options — setting it fails the entire workspace
  save, taking the cards and charts down with it in the same transaction.

### Every list endpoint answers the same way

`list_bills`, `list_purchases`, `list_returns` and `live_stock` all return
`rows`, `total`, `page` and `pages`, because one browser control — `K.pager` —
reads all four and draws itself from them. An endpoint that answers differently
does not fail loudly; it silently renders no pager at all, which is why
`TestTheListContract` asserts the four keys rather than trusting each screen.

Two traps live in that contract. `total` must be the real count, not
`len(rows)` — a pager built on the fetched slice walks off the end of a list it
thinks is short — and the *empty* early-return has to carry `pages` too, because
that is the branch everybody forgets.

`list_purchases` merges three doctypes into one page, so it asks the meta what
each one has rather than assuming they match: only `Purchase Invoice` carries
`bill_no`, and `Purchase Order` has no `is_return`.

### Reports are Script Reports

Because a Query Report cannot narrow itself to the caller's User Permissions.
Every report is one SQL statement with a `{conditions}` placeholder that
`reporting.run_query` fills with the date range, the chosen shop and — always —
the shops the reader may see.

A report's `ref_doctype` must be a **parent** doctype: `query_report` demands the
`report` permission on it, and a child table has no permissions, so a report
pointed at one is refused for every real user and passes as Administrator.

### The floor is a basket with a name on it

`/texmobile` is a tablet app for salespeople. A customer walks in, the
salesperson takes a name and a mobile number, and builds a **`Tex Sales
Session`** by scanning hang tags with the camera or picking from the shop's
stock. At the till the cashier picks the session from the **Floor** list (or
scans its QR / Code128 code) and its lines land in the POS cart. From there it
is the counter's ordinary path: the bill is a Sales Invoice built by
`api/pos.py`, and a session posts nothing — not a second invoice system, the
same reasoning as `Tex Held Bill`.

- **Status** runs Open → Sent to Counter → At Counter → Billed, or Cancelled with
  a reason. *Billed* is set only by the Sales Invoice `on_submit` hook from
  `tex_sales_session` on the bill, so it always means there is a bill;
  cancelling the bill puts the customer back in the counter's list.
- **The salesperson is credited.** `_build_invoice` puts the session's Sales
  Person on the bill's `sales_team`; the cashier stays on it as `tex_cashier`.
- **No Customer until the till.** The session matches an existing customer by
  mobile at the start (that is how a returning customer is recognised), but a
  new Customer is only made when the cashier takes the basket — a browser who
  walks out leaves no master behind.
- **Once a cashier has it, the floor cannot change it.** Two people editing one
  basket is how a bill ends up different from the bag.

**The shop is chosen once, and never named again.** Rule 5 says nothing accepts
a branch from the caller, but a salesperson may cover two shops. So the choice
is made once, after sign-in, from the shops the account may work at — the
employee's own, any `Branch` User Permission, or every shop for head office —
and `choose_branch` checks it and keeps it in the cache against the login's
`sid`. Every floor endpoint goes through `_floor()`, which reads it back (and
re-checks it). It is the same bargain `open_session` strikes for a till. The
audit knows `_floor` and `_floor_session` as guards.

**Scanning** uses the browser's `BarcodeDetector` where it exists (Chrome on
Android) and the vendored ZXing build (`public/js/vendor/zxing.min.js`,
Apache-2.0) everywhere else — iPads and desktops. The camera needs a secure
context: https, or localhost. On plain http the tablet reads a photo of the
tag instead. A tag is read again only after it leaves the frame, not on a
timer, or a tag held still for five seconds goes in three times.

**Dye lots come from `get_batch_qty`.** In v15 a lot travels in a Serial and
Batch Bundle and `Stock Ledger Entry.batch_no` is blank, so a ledger read finds
no lots at all — which is why the counter never offered one until this was
changed.

## The setup-wizard gap

A site raised with `bench new-site` and `install-app` has never run ERPNext's
setup wizard, so a whole layer of small fixtures is absent — and each surfaces
much later, as an error in whatever was being done at the time:

| Missing | What breaks |
|---|---|
| `Warehouse Type: Transit` | the first Company fails |
| `Gender` | the first Employee fails |
| `Stock Entry Type` | a receipt asks for a source warehouse |
| `Fiscal Year` | nothing posts at all |
| `Party Type` | any journal against a customer is refused |
| `Mode of Payment` | a till cannot open |
| `UOM: Nos`, Item Group root, `UOM Category` | items and conversions fail |

`setup/install_defaults._setup_framework_records()` fills them, idempotently.
Two more gaps it closes: ERPNext's standard chart has no *leaf* bank account
(card and UPI would bank into a group account and fail at submit), and the
Branch accounting dimension's fields are only built inline under
`frappe.flags.in_test` — otherwise they are enqueued on the long queue, which
never runs if no worker is up.

## Things that will bite

- **`apply_strict_user_permissions` is on.** A Link to Employee on a transaction
  becomes an access rule, because ERPNext gives every employee a User Permission
  on their own record. `tex_cashier`, `tex_counter` and `tex_pos_opening_entry`
  all carry `ignore_user_permissions` for that reason — without it a manager
  cannot read a bill anybody else rang up.
- **Selling a batched item** raises a `Serial and Batch Bundle` and saves it
  *without* `ignore_permissions`. Every fabric is batched, so the counter roles
  need permission on it or a cashier can sell a shirt and not a metre of cloth.
- **Frappe's Jinja is sandboxed.** Building a dict in a template needs
  `__setitem__`, which it refuses — and only at print time. Group in Python.
- **`lines` is a reserved word in MariaDB.**
- **`FrappeTestCase` rolls back per class, not per test.** Tests that share a
  fixture SKU pass or fail on the order they run in.

## Working here

```bash
bench --site tex.local run-tests --app a3_tex
bench --site tex.local execute a3_tex.setup.audit.run
bench --site tex.local execute a3_tex.setup.reports.smoke_test
bench --site tex.local execute a3_tex.setup.print_formats.smoke_test
bench build --app a3_tex
```
