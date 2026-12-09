# A3-Tex.AI

A Frappe/ERPNext v15 app for a textile and garment shop: a counter that balances
at the end of the day, a POS that sells cloth by the metre and shirts by the
size, buying from the mill, and a stock ledger anyone can read. ERPNext keeps
the ledgers; this is the shop's way of working with them.

## What this app must never rebuild

| Already owned by | Do not recreate |
|---|---|
| ERPNext | Item, Item Variant, Item Attribute, Item Barcode, Batch, UOM, Customer, Supplier, Sales Invoice, Purchase Order, Purchase Receipt, Purchase Invoice, Payment Entry, Journal Entry, Stock Entry, Stock Reconciliation, Landed Cost Voucher, Bin, Stock Ledger Entry, Item Price, Pricing Rule, POS Profile, POS Opening Entry |
| india_compliance | GSTIN and GST category on parties, GST accounts and tax templates, HSN codes, place of supply, the GSTR reports |

A3-Tex owns the counter session's close, the textile catalogue's own masters,
the purchase-return record, the floor's sales session, and the screens.

## The rules

1. **A `www/tex/` or `www/texmobile/` page is a shell.** Guard, context, render
   — no queries, no business logic. Every one is ~10 lines; copy
   `www/tex/dashboard.py` (or `www/texmobile/home.py` for the floor).
2. **The browser only calls `api/*`.** Every whitelisted endpoint opens with
   `_me()`, `require_permission` or `require_role`. `setup/audit.py` reads the
   source at test time and fails the build otherwise.
3. **`api/*` orchestrates; the doctype posts.** Call the document that owns the
   rule — Sales Invoice, Purchase Receipt, Stock Entry, Journal Entry. Never
   write a GL Entry, a Stock Ledger Entry or a Bin row by hand, and never build
   a second invoice, payment or stock system. `tests/test_no_ledger_writes.py`
   walks the source and asserts it.
4. **Never create anything through the desk UI.** Doctypes go in
   `<module>/doctype/`, fields on ERPNext doctypes in `setup/custom_fields.py`,
   permissions in `setup/permissions.py`. A record made in a browser is
   invisible to git and missing from a fresh install. There are no fixtures.
5. **Branch scopes everything.** `_me()` gives the employee's shop; refuse
   another shop's document by name. Nothing accepts a branch from the caller.
6. **Messages are for the person at the counter.** "There is only Rs 1,200 in
   the till. Refund by UPI or ask your manager." — never a field name, a rule
   number or an exception class.

## Three rules this app adds

7. **A counter is never named by the browser.** The till is derived server-side
   from the one open `POS Opening Entry` for the signed-in user. Only
   `open_session` accepts a `pos_profile`, and it checks the branch and the
   profile's own user list first.
8. **Every expected figure at day-close is recomputed from the ledger.** The
   browser supplies the counted cash and the denominations. Nothing else.
9. **The floor's shop is chosen once.** `/texmobile` asks which shop after
   sign-in; only `choose_branch` takes a branch, it checks it against the
   account, and every floor endpoint reads it back through `_floor()`.

## Working here

- Tests: `bench --site tex.local run-tests --app a3_tex`. Every change gets one;
  doctype tests beside the doctype, page and API tests in `tests/test_<thing>.py`.
- Audit: `bench --site tex.local execute a3_tex.setup.audit.run` must report that
  every whitelisted method checks a permission.
- Migrations for live sites: `patches/x.py` plus a line in `patches.txt`.
- Demo data lives in `demo/` and never runs on a customer's site.
- The shop app's design language is `public/css/a3_tex.css` — this app's own kit,
  no shared assets. After changing CSS or JS nothing else is needed:
  `asset_version()` busts the cache from file mtimes.
- Python is tab-indented, double-quoted, 110 columns (ruff).

## Layout

```
a3_tex_retail/      Tex Held Bill · Tex Return Reason · Tex Sales Session (+ item) · selling reports
a3_tex_counter/     Tex Counter Closing (+ detail) · Tex Cash Denomination · cash reports
a3_tex_purchase/    Tex Purchase Return (+ item) · buying reports
a3_tex_catalogue/   Tex Fabric Type · Tex Season · Tex Size Chart (+ rows)
a3_tex_inventory/   stock reports
a3_tex_operations/  Tex Branch Profile · A3 Tex Settings
a3_tex_dashboard/   cards, charts, the A3 Tex workspace
www/tex/            the shop app (/tex/*) — shells only
www/texmobile/      the floor app for salespeople's tablets (/texmobile/*) — shells only
api/                whitelisted endpoints, one module per screen
setup/              installers, re-run on every migrate
utils/              branch · permissions · naming · barcode
overrides/          hooks on ERPNext doctypes
templates/          print formats
public/css | js/    a3_tex.css — this app's own kit; texmobile.css + texmobile*.js for the floor
reporting.py        the {conditions} engine every report is built on
patches/ demo/ tests/
```

**Read `docs/ARCHITECTURE.md` before changing anything structural.** It records
why a counter is a POS Profile, why `POS Closing Entry` cannot be used, why the
GST slab is seed data, and the seven setup-wizard records whose absence breaks
a fresh site in ways that look like something else.
