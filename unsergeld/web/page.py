"""View -> HTML. The page needs no script; booking lists fold with <details>."""

from datetime import date
from decimal import MAX_PREC, ROUND_HALF_UP, Decimal, localcontext
from html import escape
from typing import NamedTuple

from unsergeld.german import format_amount
from unsergeld.model import CATEGORIES, INCOME, Category, Entry, Month, View

_MONTHS = (
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
)

_MARK = '<small class="doubt">● bitte bestätigen</small>'

_STYLE = """
:root{color-scheme:light dark;--bg:#faf9f5;--soft:#f0eee6;--ink:#141413;--mute:#6b6a63;
--line:#e3e0d5;--warn:#a96a0f;--warnbg:#f6e7c8;
--serif:ui-serif,"New York","Iowan Old Style",Georgia,serif;
--sans:ui-sans-serif,-apple-system,"Segoe UI",sans-serif}
@media (prefers-color-scheme:dark){:root{--bg:#1c1b19;--soft:#282622;--ink:#f4f1e8;
--mute:#aaa699;--line:#3a3731;--warn:#e6b15c;--warnbg:#43341b}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 var(--sans)}
main{max-width:1040px;margin:0 auto;padding:40px 28px 100px;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;
gap:16px;margin-bottom:64px}
header b{font-size:19px;font-family:var(--serif)}
a{color:inherit;text-decoration:none}
nav{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}
nav a{background:var(--soft);border:1px solid var(--line);
border-radius:999px;padding:7px 18px}
h2,h3{font-weight:400;margin:0}
h3{font-size:21px;font-weight:600}
.big,.sum,.hero p,h2{font-family:var(--serif);letter-spacing:-.02em}
.hero{text-align:center}
.big{font-size:clamp(80px,17vw,180px);line-height:1;white-space:nowrap}
/* A long number shrinks to the width that main leaves it. */
.big[style]{font-size:min(clamp(80px,17vw,180px),
calc((100vw - 56px) / var(--chars) / .56))}
.hero p{font-size:28px;line-height:1.3;margin:12px 0}
.categories{margin-top:72px}
.row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 32px;
align-items:baseline;padding:30px 0;border-bottom:1px solid var(--line)}
.sum{font-size:min(52px,14vw);line-height:1;white-space:nowrap;margin-left:auto}
.row details{flex-basis:100%;min-width:0}
summary{cursor:pointer;color:var(--mute)}
.quiet{color:var(--mute);margin:24px 0 0}
ul{list-style:none;margin:12px 0 0;padding:0}
li{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 24px;padding:10px 0}
/* The amount moves below before a word of the name has to break. */
li>span:first-child{flex:1 1 0;max-width:100%;overflow-wrap:break-word}
li>span:nth-child(2){white-space:nowrap;margin-left:auto}
li form{display:flex;flex-wrap:wrap;gap:8px;flex-basis:100%;margin-top:6px}
small{display:block;color:var(--mute);font-size:15px}
.more{margin-top:48px}
.notice{background:var(--warnbg);border-radius:20px;
padding:20px 28px;margin-bottom:48px}
.notice b{color:var(--warn)}
h2{font-size:30px;text-align:center;margin-top:48px}
.asks h2{text-align:left;margin:88px 0 20px}
.ask{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;
gap:12px 24px;background:var(--soft);border-radius:20px;
padding:24px 28px;margin-bottom:14px}
.ask p{margin:0;min-width:0}
.amount{white-space:nowrap}
.why{display:block;color:var(--mute)}
.answers{display:flex;flex-wrap:wrap;gap:8px}
/* On a phone the card takes more of the width, so that long words stay whole. */
@media (max-width:420px){.ask{margin-inline:-16px;padding:20px 12px}}
button,select{font:inherit;color:inherit;background:var(--soft);
border:1px solid var(--line);border-radius:999px;padding:7px 18px;cursor:pointer}
.ask button{background:var(--bg)}
button:focus-visible,select:focus-visible,textarea:focus-visible{outline:3px solid var(--warn);
outline-offset:2px}
.doubt{color:var(--warn)}
label{display:block;margin:16px 0}
textarea{display:block;width:100%;font:inherit;color:inherit;background:var(--soft);
border:1px solid var(--line);border-radius:12px;padding:10px 14px}
"""


def _name(month: Month) -> str:
    return f"{_MONTHS[month.month - 1]} {month.year}"


def _euros(amount: Decimal) -> str:
    return f"{format_amount(amount)} €"


def _whole_euros(amount: Decimal) -> str:
    with localcontext(prec=MAX_PREC, rounding=ROUND_HALF_UP):
        # Adding nothing takes the sign off "-0".
        rounded = amount.quantize(Decimal(1)) + 0
    return f"{rounded:,} €".replace(",", ".")


def _total(amount: Decimal) -> str:
    text = _whole_euros(amount)
    # Up to seven characters fit a phone at full size.
    length = f' style="--chars:{len(text)}"' if len(text) > 7 else ""
    return f'<div class="big"{length}>{text}</div>'


def _step(month: Month, by: int) -> Month:
    year, index = divmod(month.year * 12 + month.month - 1 + by, 12)
    return Month(year, index + 1)


def _link(month: Month, label: str) -> str:
    return f'<a href="/?monat={month.year:04}-{month.month:02}">{label}</a>'


def _month_choice(view: View, today: date) -> str:
    parts = []
    if view.months and view.months[0] < view.month:
        before = _step(view.month, -1)
        parts.append(_link(before, f"‹ {_name(before)}"))
    parts.append(f"<span>{_name(view.month)}</span>")
    if view.month < max((Month.of(today), *view.months)):
        after = _step(view.month, 1)
        parts.append(_link(after, f"{_name(after)} ›"))
    return f'<nav aria-label="Monat">{" ".join(parts)}</nav>'


def _name_of(entry: Entry) -> str:
    return escape(entry.booking.counterparty) or "ohne Namen"


class _Forms(NamedTuple):
    """What the category forms of the booking lists need."""

    month: Month
    csrf: str
    # Token and category of a refused form, shown in place of what is stored.
    chosen: tuple[str, str] | None

    def holds_chosen(self, entries: tuple[Entry, ...]) -> bool:
        return self.chosen is not None and any(
            entry.token == self.chosen[0] for entry in entries
        )


def _select(entry: Entry, forms: _Forms) -> str:
    current = entry.category or ""
    if forms.chosen is not None and forms.chosen[0] == entry.token:
        current = forms.chosen[1]
    offered = [(name, name) for name in CATEGORIES]
    if entry.category is None:
        offered.insert(0, ("", "Kategorie wählen"))
    if entry.kind == "refund":
        offered.append((INCOME, "Einnahme (keine Kategorie)"))
    options = "".join(
        f'<option value="{value}"{" selected" if value == current else ""}>'
        f"{label}</option>"
        for value, label in offered
    )
    return (
        f'<form method="post" action="/categorise">{_hidden(forms.csrf, forms.month)}'
        f'<input type="hidden" name="token" value="{entry.token}">'
        f'<select name="category" aria-label="Kategorie für {_name_of(entry)}">'
        f"{options}</select><button>Übernehmen</button></form>"
    )


def _entries(entries: tuple[Entry, ...], sign: int, forms: _Forms) -> str:
    items = "".join(
        f"<li><span>{_name_of(entry)}"
        f"<small>{entry.booking.booked:%d.%m.} {escape(entry.booking.purpose)}"
        f"{' · Erstattung' if entry.kind == 'refund' else ''}</small>"
        f"{_MARK if entry.doubts else ''}"
        f"</span><span>{_euros(sign * entry.booking.amount)}</span>"
        f"{_select(entry, forms)}</li>"
        for entry in entries
    )
    return f"<ul>{items}</ul>"


def _count(entries: tuple[Entry, ...]) -> str:
    return "1 Buchung" if len(entries) == 1 else f"{len(entries)} Buchungen"


def _category(category: Category, forms: _Forms) -> str:
    state = " open" if forms.holds_chosen(category.entries) else ""
    bookings = (
        f"<details{state}><summary>{_count(category.entries)}</summary>"
        f"{_entries(category.entries, -1, forms)}</details>"
    )
    return (
        f'<section class="row"><h3>{escape(category.name)}</h3>'
        f'<span class="sum">{_whole_euros(category.spent)}</span>{bookings}</section>'
    )


def _categories(categories: tuple[Category, ...], forms: _Forms) -> str:
    rows = "".join(_category(each, forms) for each in categories if each.entries)
    empty = ", ".join(escape(each.name) for each in categories if not each.entries)
    quiet = f'<p class="quiet">Ohne Buchungen: {empty}</p>' if empty else ""
    return f'<div class="categories">{rows}{quiet}</div>'


def _figures(view: View, today: date, forms: _Forms) -> str:
    if view.month not in view.months:
        return f"<h2>Im {_name(view.month)} gibt es keine Buchungen.</h2>"
    so_far = "bisher " if view.month == Month.of(today) else ""
    return (
        f'<section class="hero">{_total(view.total_spent)}'
        f"<p>{so_far}ausgegeben im {_name(view.month)}.</p></section>"
        f"{_categories(view.categories, forms)}"
    )


def _button(action: str, label: str, token: str, month: Month, csrf: str) -> str:
    return (
        f'<form method="post" action="{action}">{_hidden(csrf, month)}'
        f'<input type="hidden" name="token" value="{token}">'
        f"<button>{label}</button></form>"
    )


def _hidden(csrf: str, month: Month) -> str:
    """What every form carries: the proof it is ours and the month to return to."""
    return (
        f'<input type="hidden" name="csrf" value="{csrf}">'
        f'<input type="hidden" name="monat" value="{month.year:04}-{month.month:02}">'
    )


def _question(entry: Entry) -> tuple[str, str, str]:
    """The question, the label that counts the booking and the one that does not."""
    between = "transfer_tie" in entry.doubts or "own_name" in entry.doubts
    if "similar" not in entry.doubts:
        kind = "Ausgabe" if entry.booking.amount < 0 else "Einnahme"
        question = "Ist das Geld zwischen euren Konten?"
        return question, f"Nein, {kind}", "Ja, Umbuchung"
    if between:
        question = "Zwischen euren Konten oder doppelt gebucht?"
        return question, "Zählt", "Zählt nicht"
    question = "ein zweites Mal mit anderem Zweck. Doppelt?"
    return question, "Echt, zählt", "Doppelt, zählt nicht"


def _card(entry: Entry, view: View, today: date, csrf: str) -> str:
    booking = entry.booking
    question, counts, does_not = _question(entry)
    day = f"{booking.booked:%d.%m.}"
    if booking.booked.year != today.year:
        day += f"{booking.booked.year}"
    purpose = f" „{escape(booking.purpose)}“" if booking.purpose else ""
    side = "an" if booking.amount < 0 else "von"
    confirm = _button("/confirm", counts, entry.token, view.month, csrf)
    exclude = _button("/exclude", does_not, entry.token, view.month, csrf)
    # A question about money between accounts has the answer that says so first.
    answers = (confirm, exclude) if "similar" in entry.doubts else (exclude, confirm)
    return (
        '<article class="ask"><p>'
        f'<b><span class="amount">{_euros(abs(booking.amount))}</span> '
        f"<span>{side} {_name_of(entry)}</span></b>"
        f'<span class="why">{day}{purpose}: {question}</span></p>'
        f'<div class="answers">{"".join(answers)}</div></article>'
    )


def _asks(view: View, today: date, csrf: str) -> str:
    if not view.to_confirm:
        return ""
    cards = "".join(_card(entry, view, today, csrf) for entry in view.to_confirm)
    return f'<section class="asks"><h2>Bitte kurz bestätigen</h2>{cards}</section>'


def _fold(summary: str, content: str, unfolded: bool = False) -> str:
    state = " open" if unfolded else ""
    return (
        f'<details class="more"{state}><summary>{summary}</summary>{content}</details>'
    )


def _income(view: View, forms: _Forms) -> str:
    if not view.income:
        return ""
    return _fold(
        f"Einnahmen ({len(view.income)})",
        _entries(view.income, 1, forms),
        unfolded=forms.holds_chosen(view.income),
    )


_KINDS = {"transfer": "Umbuchung", "excluded": "ausgeschlossen"}


def _not_counted(view: View, csrf: str) -> str:
    if not view.not_counted:
        return ""
    items = "".join(
        f"<li><span>{_name_of(entry)}<small>{entry.booking.booked:%d.%m.} "
        f"{escape(entry.booking.purpose)} · {_KINDS[entry.kind]}</small></span>"
        f"<span>{_euros(entry.booking.amount)}</span>"
        f"{_button('/confirm', 'Doch mitzählen', entry.token, view.month, csrf)}</li>"
        for entry in view.not_counted
    )
    return _fold(f"Nicht gezählt ({len(view.not_counted)})", f"<ul>{items}</ul>")


def _area(name: str, label: str, content: str) -> str:
    # A browser drops one line break right behind the opening tag.
    text = escape(content)
    return f'<label>{label}<textarea name="{name}" rows="3">\n{text}</textarea></label>'


def _settings(view: View, csrf: str, typed: tuple[str, str] | None) -> str:
    stored = ("\n".join(view.own_ibans), "\n".join(view.own_names))
    ibans, names = typed or stored
    form = (
        f'<form method="post" action="/own">{_hidden(csrf, view.month)}'
        f"{_area('ibans', 'Eigene IBANs, eine je Zeile', ibans)}"
        f"{_area('names', 'Eigene Namen, einer je Zeile', names)}"
        "<button>Speichern</button></form>"
    )
    return _fold("Einstellungen", form, unfolded=typed is not None)


def _unread(view: View) -> str:
    if not view.unread_files:
        return ""
    files = "".join(
        f"<li>{escape(unread.name)}: {escape(unread.reason)}</li>"
        for unread in view.unread_files
    )
    return (
        '<div class="notice"><b>Die Summen sind unvollständig.</b> '
        f"Nicht gelesen:<ul>{files}</ul></div>"
    )


def _notice(message: str) -> str:
    return f'<div class="notice"><b>{escape(message)}</b></div>' if message else ""


def render(
    view: View | None,
    today: date,
    message: str = "",
    csrf: str = "",
    typed: tuple[str, str] | None = None,
    chosen: tuple[str, str] | None = None,
) -> str:
    """Without a view the page holds the message only.

    typed: what a refused settings form held, shown in place of what is stored.
    chosen: the same for a refused category form, as token and category.
    """
    choice = body = ""
    if view is not None and view.data_error:
        body = _notice(view.data_error) + _unread(view)
        # A refused change of such a file says the same as the file itself.
        if message == view.data_error:
            message = ""
    elif view is not None:
        choice = _month_choice(view, today)
        forms = _Forms(view.month, csrf, chosen)
        body = (
            _unread(view)
            + _figures(view, today, forms)
            + _asks(view, today, csrf)
            + _income(view, forms)
            + _not_counted(view, csrf)
            + _settings(view, csrf, typed)
        )
    return (
        '<!doctype html>\n<html lang="de">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>Unser Geld</title>\n<style>{_STYLE}</style>\n</head>\n<body>\n<main>\n"
        f"<header><b>Unser Geld</b>{choice}</header>\n{_notice(message)}{body}\n"
        "</main>\n</body>\n</html>\n"
    )
