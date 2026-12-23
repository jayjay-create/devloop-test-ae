"""View -> HTML. The page needs no script; booking lists fold with <details>."""

from datetime import date
from decimal import MAX_PREC, ROUND_HALF_UP, Decimal, localcontext
from html import escape

from unsergeld.german import format_amount
from unsergeld.model import Category, Entry, Month, View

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
li span:first-child{flex:1 1 0;max-width:100%;overflow-wrap:break-word}
li span:last-child{white-space:nowrap;margin-left:auto}
small{display:block;color:var(--mute);font-size:15px}
.more{margin-top:48px}
.notice{background:var(--warnbg);border-radius:20px;
padding:20px 28px;margin-bottom:48px}
.notice b{color:var(--warn)}
h2{font-size:30px;text-align:center;margin-top:48px}
"""


def _name(month: Month) -> str:
    return f"{_MONTHS[month.month - 1]} {month.year}"


def _euros(amount: Decimal) -> str:
    return f"{format_amount(amount)} €"


def _whole_euros(amount: Decimal) -> str:
    with localcontext(prec=MAX_PREC, rounding=ROUND_HALF_UP):
        rounded = amount.quantize(Decimal(1))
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


def _entries(entries: tuple[Entry, ...], sign: int) -> str:
    items = "".join(
        "<li><span>"
        f"{escape(entry.booking.counterparty) or 'ohne Namen'}"
        f"<small>{entry.booking.booked:%d.%m.} {escape(entry.booking.purpose)}</small>"
        f"</span><span>{_euros(sign * entry.booking.amount)}</span></li>"
        for entry in entries
    )
    return f"<ul>{items}</ul>"


def _count(entries: tuple[Entry, ...]) -> str:
    return "1 Buchung" if len(entries) == 1 else f"{len(entries)} Buchungen"


def _category(category: Category) -> str:
    bookings = (
        f"<details><summary>{_count(category.entries)}</summary>"
        f"{_entries(category.entries, -1)}</details>"
    )
    return (
        f'<section class="row"><h3>{escape(category.name)}</h3>'
        f'<span class="sum">{_whole_euros(category.spent)}</span>{bookings}</section>'
    )


def _categories(categories: tuple[Category, ...]) -> str:
    rows = "".join(_category(each) for each in categories if each.entries)
    empty = ", ".join(escape(each.name) for each in categories if not each.entries)
    quiet = f'<p class="quiet">Ohne Buchungen: {empty}</p>' if empty else ""
    return f'<div class="categories">{rows}{quiet}</div>'


def _figures(view: View, today: date) -> str:
    if view.month not in view.months:
        return f"<h2>Im {_name(view.month)} gibt es keine Buchungen.</h2>"
    so_far = "bisher " if view.month == Month.of(today) else ""
    income = ""
    if view.income:
        income = (
            f'<details class="more"><summary>Einnahmen ({len(view.income)})</summary>'
            f"{_entries(view.income, 1)}</details>"
        )
    return (
        f'<section class="hero">{_total(view.total_spent)}'
        f"<p>{so_far}ausgegeben im {_name(view.month)}.</p></section>"
        f"{_categories(view.categories)}"
        f"{income}"
    )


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


def render(view: View | None, today: date, message: str = "") -> str:
    """Without a view the page holds the message only."""
    notice = f'<div class="notice"><b>{escape(message)}</b></div>' if message else ""
    choice = body = ""
    if view is not None:
        choice = _month_choice(view, today)
        body = _unread(view) + _figures(view, today)
    return (
        '<!doctype html>\n<html lang="de">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>Unser Geld</title>\n<style>{_STYLE}</style>\n</head>\n<body>\n<main>\n"
        f"<header><b>Unser Geld</b>{choice}</header>\n{notice}{body}\n"
        "</main>\n</body>\n</html>\n"
    )
