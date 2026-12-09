# A3-Tex.AI — using the shop app

Everything happens at **`/tex`**. Sign in with the email and password your
manager set up for you. The shop app is the only thing your account opens — the
ERPNext desk is not yours and does not need to be.

## Every day, in order

### 1. Open your till

**Counter → Open this till.** Pick your counter, count what is physically in the
drawer, and type it in. That figure is what the end of the day is measured
against, so count it properly.

You cannot bill until a till is open. If you go to Sales without one, the app
brings you here instead.

Two people cannot share one till, and one person cannot have two open.

### 2. Sell

**Sales.** Scan the tag, or type a name, a style number or a colour.

- Search shows **styles**, not sizes. Tap one and the size × colour grid opens
  with the number on the shelf in each box.
- Cloth gets a decimal box — 3.5 metres is 3.5 metres.
- Tap the customer bar to put a name and number on the bill, or leave it as a
  walk-in.
- **Hold** parks a cart while somebody goes to look at another rack. **Recall**
  brings it back. Holding costs nothing and burns no bill number.
- **Take payment** works out the real total including GST, then lets you split
  it: cash, card, UPI, in any combination. Cash is what the customer *handed
  over* — the change works itself out.

The receipt prints itself.

**Customers from the floor.** The **Floor** button at the top of Sales shows
every customer a salesperson is serving on a tablet — the ones walking to the
till first, with an orange edge. Tap **Bill this** and their basket lands on the
bill: every line, quantity, dye lot and note, in the customer's name. Or simply
scan the QR or barcode the customer shows you. The bill is credited to the
salesperson who served them. If the customer changes their mind, clear the bill
and they go back to the list.

> **A note on prices.** A kurta at Rs 1,000 or less is 5% GST; above that it is
> 12%. If you price something close to the line the app says so, because the
> difference is real money and the jump is easy to miss.

### 3. Take things back

**Returns.** Find the bill — its number, the customer's mobile, or scan the tag.

Tick what is coming back. The app shows how much of each line *can* still come
back, so you see the limit before you type it. Pick a reason, then choose how
the money goes:

| | |
|---|---|
| **Cash** | out of today's drawer |
| **Card / UPI reversal** | back the way it came |
| **Credit note** | they keep it on account |
| **Swap for something else** | an exchange |

Tick **damaged** on a line and it goes to the damaged shelf instead of back on
the rack.

Some things cannot come back at all — cut cloth, altered garments — and the app
will say so.

**Swap for something else** takes the old thing back and rings up the new one,
then settles the difference. If the new thing costs more, the customer pays the
difference and nothing else. If it costs less, they get the rest back.

### 4. Close the till

**Counter → Count and close.** Count the notes into the boxes and the total
fills itself in, or type the total straight in.

The app tells you what the books say should be there, and what you are out by. A
small difference you can close yourself; a larger one needs a manager. Print the
slip and hand it over.

If a cashier has gone home without closing, a manager can close it for them —
with a reason, which is recorded.

## On the shop floor — the tablet

Salespeople use **`/texmobile`** on a tablet. It installs to the home screen like
an app (*Add to Home screen*) and opens full-screen.

1. **Sign in, then pick your shop.** You see only the shops you are set up for —
   your own, plus any a manager has added. Everything you do counts at that shop.
2. **New customer.** Type their mobile number first: a returning customer is
   recognised, with their visits and what they bought last. Add the name and,
   if you like, what they are looking for.
3. **Fill the basket.** Either
   - **Scan tags** — hold each hang tag up to the camera; it goes straight in,
     with a beep. A style asks for the size; cloth asks for the metres and the
     dye lot. A Bluetooth scanner paired with the tablet works too.
   - **Pick from stock** — search the shop's shelf, tap a style, and tap sizes in
     the grid (each tap is one more piece). "Also at Kozhikode" tells you who else
     has it.
   Change quantities with − and +; add a note on a piece (*shorten sleeves*).
4. **Send to counter.** The customer is given a token (*say #17 at the counter*)
   and the tablet shows a QR and barcode the cashier can scan. You can still add
   to the basket until the cashier picks it up.
5. **Didn't buy?** Close it with the reason — *size not available*, *price* —
   because that is how the shop learns what to stock. If they come back, reopen
   it. **Delete** is only for a session started by mistake.

**Customers** lists everybody: *Active*, *Billed*, *Didn't buy*, for you or for
the whole shop, with today's numbers and who is leading on the floor.
**Price check** answers "how much, which sizes, who else has it" without a
customer attached. **WhatsApp** sends the customer the list of what they picked.

The live camera needs the site on **https** (or the tablet opened on the server
itself). On plain http the tablet asks for a photo of the tag instead.

## Buying

**Purchases → New purchase.**

Pick the supplier — or add them on the spot. Then add what arrived:

- A **style** opens the size grid. Tick the sizes that came in this colour, then
  type the numbers across. *Three, six, six, three* is eighteen pieces and five
  keystrokes.
- **Cloth** takes a quantity and the unit you bought it in. Four than at thirty
  metres becomes a hundred and twenty metres of stock.

For each line, type the **cost**, the **MRP** and what it will **sell at**. The
selling price goes live the moment you post the receipt — which is when a cloth
shop actually decides it.

**Post it** and you get the goods-received note and a sheet of tags, one per
garment.

Depending on how your shop is set up, this makes an order, a receipt, or the
bill directly. The screen is the same either way; your manager sets which.

### Sending something back to a supplier

**Purchase Returns.** Find their bill or receipt, tick the lines, pick a reason.
The app tells you what will happen before you commit — whether the goods just go
back, or the bill is reduced too, or both. Print the return note to travel with
the goods.

A **rate difference** is the odd one out: nothing physically goes back, only the
price is corrected. The app says so.

## Stock

**Stock** shows what is on the shelves — as a list, as size runs by style, or
just what is nearly out. Tap anything to see its ledger.

- **Move stock** shifts things between shelves.
- **Write off** sends damaged goods to the damaged shelf.
- **Stock count** corrects the books to what is actually there. If they already
  agree, it says so rather than posting nothing.

**Stock Ledger** answers "where did the six maroon larges go?" — opening, every
movement, closing, with every row clickable through to the bill or receipt
behind it. Download it if somebody wants it in a spreadsheet.

## Reports

**Reports.** Grouped the way a shop thinks, and each one described by what it
answers rather than by its name. Pin the ones you use.

The ones people actually open:

- **Daily Cash Position** — where the cash went, per day.
- **Cash Variance** — the tills that did not balance. Usually empty; that is the
  point.
- **Size Colour Sales Matrix** — style down, size across. This is the one you
  reorder from.
- **Slow And Dead Stock** — the racks nobody has touched, with the money
  standing still in them.
- **Reorder And Low Stock** — what is nearly gone and how fast it has been going.

You see your own shop. A manager sees the whole chain.

## When something is refused

The app tries to say what is wrong and what to do about it, not what went wrong
inside it. *"There is only Rs 1,200 in the till. Refund by UPI, or give a credit
note."* If you get a message that does not tell you what to do next, that is
worth reporting.
