### A3-Tex.AI

Textile and garment shop management for ERPNext.

ERPNext keeps the ledgers. A3-Tex adds what a cloth shop needs on top of them: a
counter that opens with a cash float and closes with a counted drawer, a POS that
sells a shirt by the piece and a fabric by the metre, a purchase desk that takes a
whole size run in five keystrokes, and a stock ledger the person behind the
counter can actually read.

### What it does

- **A till per counter.** Opening float, live drawer, day-close with a counted
  variance and a Journal Entry for the difference.
- **A POS that knows cloth.** Size × colour grids, metres to two decimals,
  multi-tender, hold and recall, thermal receipts.
- **A floor app for salespeople's tablets** (`/texmobile`). Take the customer's
  name and mobile, scan hang tags with the camera or pick from stock, and send
  the basket to the counter — where the cashier calls it up from the **Floor**
  list (or scans its QR) and bills it, credited to the salesperson.
- **Returns and exchanges** built on ERPNext's own return documents — cash, card
  reversal, credit note, or a straight swap.
- **Buying** the full way round: order, receipt, bill — or the short way, by a
  setting. Retail prices and barcodes are set when the goods land.
- **Returns to suppliers**, in whichever of four shapes the situation calls for,
  with the reason recorded.
- **A stock ledger in the shop app**, not only in the desk.
- **Fourteen reports**, grouped the way a shop thinks.
- **Textile GST** — 5% at or below Rs 1,000 a piece, 12% above, per line.

### Installing

```bash
bench new-site tex.local
bench --site tex.local install-app erpnext
bench --site tex.local install-app india_compliance
bench --site tex.local install-app a3_tex
bench --site tex.local migrate
```

`a3_tex` goes last: its installer reads doctypes the other apps bring. A site
made this way has never run ERPNext's setup wizard, and the installer fills the
records that leaves missing — see `docs/ARCHITECTURE.md`.

Then make a Company, a Branch and a `Tex Branch Profile`, and provision staff:

```bash
bench --site tex.local execute a3_tex.setup.staff_portal.provision
```

The shop is at **`/tex`**. Sign in at `/tex/login`.

### A shop to look at

```bash
bench --site tex.local execute a3_tex.demo.install.run
```

Seeds a shop with two counters, five staff, a textile catalogue with real size
runs, a day of trade and a till closed twenty rupees short — then a morning on
the shop floor: eight customers on the salespeople's tablets, one in every state
(on the floor, sent to the counter, at a till, billed, didn't buy), and the
cashier's till left open so the counter's **Floor** list can be tried at once.

On a site that already has the demo shop, add just the floor:

```bash
bench --site tex.local execute a3_tex.demo.install.floor
```

| Try | Sign in | As |
|---|---|---|
| The tablet (`/texmobile/login`) | `anju@anjalitextiles.test` / `tex1234` | salesperson |
| | `deepa@anjalitextiles.test` / `tex1234` | salesperson |
| The counter (`/tex/login` → Sales → **Floor**) | `rahul@anjalitextiles.test` / `tex1234` | cashier |
| Either, seeing the whole floor | `meera@anjalitextiles.test` / `tex1234` | manager |

The tablet's camera needs the site on **https** (or opened on the server as
`localhost`); on plain http it reads a photo of the tag instead.

```bash
bench --site tex.local execute a3_tex.demo.install.add_second_shop
```

Opens a second shop, which is the only way to see the shop isolation actually
working: two cashiers, two shelves, two day books, and each refused the other's
documents.

### Checking it

```bash
bench --site tex.local run-tests --app a3_tex
bench --site tex.local execute a3_tex.setup.audit.run
bench --site tex.local execute a3_tex.setup.reports.smoke_test
bench --site tex.local execute a3_tex.setup.print_formats.smoke_test
```

`docs/USER_GUIDE.md` is for the people behind the counter.
`docs/ARCHITECTURE.md` is for whoever changes this next — read it first.

#### License

mit
