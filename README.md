# devloop-test-ae

Shows where the money goes. The program needs Python 3.14 and nothing else.

## The page

Put the CSV exports of your ING and DKB current accounts into one folder outside
this project; statements never belong in the repository. Then, in the project
folder:

    python3 -m unsergeld FOLDER [--port N]

The command prints the address of the page (by default
`http://127.0.0.1:8765/`), which is reachable from this computer only. The page
is in German. It shows the spending of the current month or of an earlier one;
every booking is in `Sonstiges` for now. A new export shows on the next load of
the page. A file that cannot be read in full is left out and named on the page.
Stop the program with Ctrl+C.

Enter your own IBANs and names under "Einstellungen", so that money moved between
your accounts does not count. A booking that may be a transfer or a duplicate
counts and is listed under "Bitte kurz bestätigen" until you decide. What you
enter is kept in `unser-geld.json` in the folder with the statements. A damaged
file is reported on the page and left as it is.

To try it, copy the invented files in `beispiele/` into a folder of your own and
start the command with that folder. The IBAN of the invented ING account is
`DE00 0000 0000 0000 0000 00`.

## The terminal report

    python3 ausgaben.py beispiel.csv

Sums a hand-made file with the columns `Datum;Betrag;Kategorie` by month.
