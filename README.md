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

Seeds a shop with two counters, four staff, a textile catalogue with real size
runs, a day of trade and a till closed twenty rupees short.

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
