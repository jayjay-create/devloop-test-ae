# devloop-test-ae

Shows where the money goes. The program needs Python 3.14 and nothing else.

## The page

Put the CSV exports of your ING and DKB current accounts into one folder outside
this project; statements never belong in the repository. Then, in the project
folder:

    python3 -m unsergeld FOLDER [--port N]

The command prints the address of the page (by default
`http://127.0.0.1:8765/`), which is reachable from this computer only. The page
is in German. It shows the spending of the current month or of an earlier one in
the categories `Wohnen`, `Lebensmittel`, `Mobilität`, `Freizeit` and
`Sonstiges`. A new export shows on the next load of the page. A file that cannot
be read in full is left out and named on the page.
Stop the program with Ctrl+C.

All money that goes out starts in `Sonstiges`. Put a booking into another
category in the list of its category: from then on every booking that names this
counterparty as a whole word, in the counterparty or the purpose, lands there,
past ones included. The newest such rule wins. A booking without a counterparty
is changed alone.
Incoming money that a rule matches is a refund and lowers its category; other
incoming money is not counted until you assign it under "Einnahmen". Choose
"Einnahme (keine Kategorie)" on a refund to make it income again: every rule
that matches it is removed, for the spending it sorted as well.

Give a category a monthly budget under "Einstellungen"; it holds for every month,
and an empty field removes it. The page then shows what the budgets leave. A
category from 80 percent of its budget is marked as nearly used up, one from
100 percent as used up or over, in words and in colour, and these stand first.
Spending in a category without a budget does not lower what is left.

Enter your own IBANs and names under "Einstellungen", so that money moved between
your accounts does not count. A booking that may be a transfer or a duplicate
counts and is listed under "Bitte kurz bestätigen" until you decide.

One click on `Speichern` under "Einstellungen", or Enter in a budget field,
saves all budgets, IBANs and names together. Only what you changed on that page
is written; the rest keeps what was saved meanwhile, for instance in a second
tab. Where one field is invalid, nothing is saved, everything typed stays and
the page names the field.

A form sent from a page that was opened before the program was restarted saves
nothing. The page then says so and keeps what you typed or chose; click once
more. As always, only what you changed is written. A page left open from before
there was one `Speichern` button does not say what you changed: each field it
sends that differs from what is stored is written.

What you enter is kept in `unser-geld.json` in the folder with the statements. A
damaged file is reported on the page and left as it is.

To try it, copy the invented files in `beispiele/` into a folder of your own and
start the command with that folder. The IBAN of the invented ING account is
`DE00 0000 0000 0000 0000 00`.

## The terminal report

    python3 ausgaben.py beispiel.csv

Sums a hand-made file with the columns `Datum;Betrag;Kategorie` by month.
