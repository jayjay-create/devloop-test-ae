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

To try it, copy the invented files in `beispiele/` into a folder of your own and
start the command with that folder.

## The terminal report

    python3 ausgaben.py beispiel.csv

Sums a hand-made file with the columns `Datum;Betrag;Kategorie` by month.
