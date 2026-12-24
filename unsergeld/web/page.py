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
--line:#e3e0d5;--ok:#56703f;--warn:#a96a0f;--over:#b0391f;--warnbg:#f6e7c8;
--serif:ui-serif,"New York","Iowan Old Style",Georgia,serif;
--sans:ui-sans-serif,-apple-system,"Segoe UI",sans-serif}
@media (prefers-color-scheme:dark){:root{--bg:#1c1b19;--soft:#282622;--ink:#f4f1e8;
--mute:#aaa699;--line:#3a3731;--ok:#a9c48c;--warn:#e6b15c;--over:#f08d70;
--warnbg:#43341b}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 var(--sans)}
main{max-width:1040px;margin:0 auto;padding:40px 28px 100px;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;
gap:16px;margin-bottom:64px}
header b{font-size:19px}
a{color:inherit;text-decoration:none}
nav{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}
nav a{background:var(--soft);border:1px solid var(--line);
border-radius:999px;padding:7px 18px}
h2,h3{font-weight:400;margin:0}
h3{font-size:21px;font-weight:700}
.big,.sum,.hero p,h2{font-family:var(--serif);letter-spacing:-.02em}
.hero{text-align:center}
.big{font-size:clamp(80px,17vw,180px);line-height:1;white-space:nowrap}
/* A long number shrinks to the width that main leaves it. */
.big[style]{font-size:min(clamp(80px,17vw,180px),
calc((100vw - 56px) / var(--chars) / .56))}
.hero p{font-size:28px;font-weight:400;line-height:1.3;margin:12px 0}
.ok{--c:var(--ok)}.warning{--c:var(--warn)}.over{--c:var(--over)}
.state{display:block;color:var(--c);font-weight:600}
.categories{margin-top:72px}
.row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 32px;
align-items:baseline;padding:30px 0}
/* Where no bar parts two rows, a line does. */
.row:not(.ok,.warning,.over,.unknown){border-bottom:1px solid var(--line)}
.sum{font-size:min(52px,14vw);line-height:1;white-space:nowrap;margin-left:auto}
.row details{flex-basis:100%;min-width:0}
.figures{margin-left:auto;text-align:right}
.of{display:block;color:var(--mute)}
.bar{flex-basis:100%;height:8px;border-radius:9px;background:var(--soft);
overflow:hidden}
.bar i{display:block;height:100%;background:var(--c,var(--mute))}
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
input,textarea{font:inherit;color:inherit;background:var(--soft);
border:1px solid var(--line);border-radius:12px;padding:10px 14px}
input{display:block;width:100%;max-width:14em}
button:focus-visible,select:focus-visible,input:focus-visible,textarea:focus-visible{outline:3px solid var(--warn);
outline-offset:2px}
.doubt{color:var(--warn)}
label{display:block;margin:16px 0}
.budget{margin:0;padding-top:8px}
textarea{display:block;width:100%}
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
    return _big(_whole_euros(amount))


def _big(text: str) -> str:
    # Up to six characters fit 320 px at full size, also in a wide serif.
    length = f' style="--chars:{len(text)}"' if len(text) > 6 else ""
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


def _exact_euros(amount: Decimal) -> str:
    """Whole euros where nothing is lost by it, as a budget is mostly typed."""
    return _whole_euros(amount) if amount == amount.to_integral() else _euros(amount)


def _excess(amount: Decimal) -> str:
    """Never "0 €" for something that is there."""
    whole = _whole_euros(amount)
    return _euros(amount) if whole == "0 €" else whole


def _state(spent: Decimal, budget: Decimal, state: str) -> str:
    if state == "ok":
        return "✓ in Ordnung"
    if state == "warning":
        return "● fast aufgebraucht"
    with localcontext(prec=MAX_PREC):
        above = spent - budget
    if not above:
        return "▲ Budget aufgebraucht"
    return f'▲ <span class="amount">{_excess(above)}</span> über Budget'


def _bar(spent: Decimal, budget: Decimal, state: str) -> str:
    width = Decimal(100)
    if state != "over":
        with localcontext(prec=MAX_PREC):
            # Rounded down, so that only a used up budget fills the bar.
            width = max(spent, Decimal(0)) * 100 // budget if budget else Decimal(0)
    return f'<div class="bar" aria-hidden="true"><i style="width:{width}%"></i></div>'


def _judged(state: str, complete: bool) -> str:
    """What may be said of a state: more bookings can only make "ok" untrue."""
    return "unknown" if state == "ok" and not complete else state


def _category(category: Category, forms: _Forms, complete: bool) -> str:
    bookings = ""
    if category.entries:
        unfolded = " open" if forms.holds_chosen(category.entries) else ""
        bookings = (
            f"<details{unfolded}><summary>{_count(category.entries)}</summary>"
            f"{_entries(category.entries, -1, forms)}</details>"
        )
    name = f"<h3>{escape(category.name)}</h3>"
    total = f'<span class="sum">{_whole_euros(category.spent)}</span>'
    spent, budget, state = category.spent, category.budget, category.state
    if budget is None or state is None:
        return f'<section class="row">{name}{total}{bookings}</section>'
    state = _judged(state, complete)
    words = ""
    if state != "unknown":
        words = f'<span class="state">{_state(spent, budget, state)}</span>'
    return (
        f'<section class="row {state}">'
        f"<div>{name}{words}</div>"
        f'<div class="figures">{total}<span class="of">von '
        f'<span class="amount">{_exact_euros(budget)}</span></span></div>'
        f"{_bar(spent, budget, state)}{bookings}</section>"
    )


def _categories(categories: tuple[Category, ...], forms: _Forms, complete: bool) -> str:
    shown = [each for each in categories if each.entries or each.budget is not None]
    rows = "".join(_category(each, forms, complete) for each in shown)
    empty = ", ".join(escape(each.name) for each in categories if each not in shown)
    without = "Ohne Buchungen" if complete else "Ohne gelesene Buchungen"
    quiet = f'<p class="quiet">{without}: {empty}</p>' if empty else ""
    return f'<div class="categories">{rows}{quiet}</div>'


def _named(names: list[str]) -> str:
    *most, last = names
    return f"{', '.join(most)} und {last}" if most else last


def _verdict(view: View, past: bool) -> tuple[str, str]:
    """The state of the month and the sentence that says it."""
    for state, one, many, ending in (
        ("over", ("ist", "war"), ("sind", "waren"), "über dem Budget"),
        ("warning", ("wird", "wurde"), ("werden", "wurden"), "knapp"),
    ):
        names = [escape(each.name) for each in view.categories if each.state == state]
        if names:
            verb = (one if len(names) == 1 else many)[past]
            return state, f"{_named(names)} {verb} {ending}."
    if past:
        return "ok", "In diesem Monat war alles in Ordnung."
    return "ok", "Diesen Monat ist alles in Ordnung."


def _left(view: View, remaining: Decimal, past: bool) -> str:
    """The words under what the budgets leave, or what goes beyond them."""
    month = _name(view.month)
    days = view.days_left
    if remaining < 0:
        if past:
            return f"mehr als alle Budgets im {month}."
        rest = {None: "", 0: "", 1: ", noch 1 Tag"}.get(days, f", noch {days} Tage")
        return f"mehr ausgegeben als alle Budgets{rest}."
    if past:
        return f"blieben im {month} übrig."
    if days is None:
        return f"bleiben im {month}."
    short = {0: "für heute", 1: "für den letzten Tag"}
    return f"bleiben {short.get(days, f'für die letzten {days} Tage')}."


def _hero(view: View, today: date, complete: bool) -> str:
    remaining = view.remaining
    if remaining is None:
        so_far = "bisher " if view.month == Month.of(today) else ""
        return (
            f'<section class="hero">{_total(view.total_spent)}'
            f"<p>{so_far}ausgegeben im {_name(view.month)}.</p></section>"
        )
    past = view.month < Month.of(today)
    state, sentence = _verdict(view, past)
    state = _judged(state, complete)
    said = "" if state == "unknown" else f'<p class="state">{sentence}</p>'
    number = _total(remaining)
    if remaining < 0:
        # The words say which way it goes, so the number stands without a sign.
        number = _big(_excess(remaining.copy_abs()))
    return (
        f'<section class="hero {state}">{number}'
        f"<p>{_left(view, remaining, past)}</p>{said}</section>"
    )


def _figures(view: View, today: date, forms: _Forms) -> str:
    # With a file left out, nothing is said that only all bookings would prove.
    complete = not view.unread_files
    where = "Im" if complete else "In den gelesenen Dateien gibt es im"
    month = _name(view.month)
    empty = ""
    if view.month not in view.months:
        # A month that has begun already has budgets to show.
        if view.month != Month.of(today) or view.remaining is None:
            none = f"{month} gibt es" if complete else month
            return f"<h2>{where} {none} keine Buchungen.</h2>"
        none = f"{month} gibt es noch" if complete else month
        empty = f'<p class="quiet">{where} {none} keine Buchungen.</p>'
    rows = _categories(view.categories, forms, complete)
    return f"{_hero(view, today, complete)}{rows}{empty}"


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


def _not_counted(view: View, csrf: str, pressed: str) -> str:
    if not view.not_counted:
        return ""
    items = "".join(
        f"<li><span>{_name_of(entry)}<small>{entry.booking.booked:%d.%m.} "
        f"{escape(entry.booking.purpose)} · {_KINDS[entry.kind]}</small></span>"
        f"<span>{_euros(entry.booking.amount)}</span>"
        f"{_button('/confirm', 'Doch mitzählen', entry.token, view.month, csrf)}</li>"
        for entry in view.not_counted
    )
    return _fold(
        f"Nicht gezählt ({len(view.not_counted)})",
        f"<ul>{items}</ul>",
        unfolded=any(entry.token == pressed for entry in view.not_counted),
    )


def _area(name: str, label: str, content: str) -> str:
    # A browser drops one line break right behind the opening tag.
    text = escape(content)
    return f'<label>{label}<textarea name="{name}" rows="3">\n{text}</textarea></label>'


def budget_field(category: str) -> str:
    """The name under which the settings form sends a budget."""
    return f"budget-{category}"


def shown_field(name: str) -> str:
    """The name under which the settings form sends back what a field showed."""
    return f"shown-{name}"


def is_shown_field(name: str) -> bool:
    return name.startswith(shown_field(""))


def _values(name: str, stored: str, sent: dict[str, str]) -> tuple[str, str]:
    """What a settings field holds and the hidden field that says what it showed.

    A refused page keeps what its form sent as shown: only that way an
    untouched field still counts as untouched when the form is sent again.
    Where sent says nothing about that, what is stored counts as shown.
    """
    value, shown = stored, stored
    if name in sent:
        value, shown = sent[name], sent.get(shown_field(name), stored)
    hidden = f'<input type="hidden" name="{shown_field(name)}" value="{escape(shown)}">'
    return value, hidden


def _budgets(view: View, sent: dict[str, str]) -> str:
    stored = dict(view.budgets)
    fields = []
    for name in CATEGORIES:
        amount = format_amount(stored[name]) if name in stored else ""
        value, shown = _values(budget_field(name), amount, sent)
        fields.append(
            f'<label class="budget">Budget {name} in Euro'
            f'<input name="{budget_field(name)}" inputmode="decimal" '
            f'autocomplete="off" value="{escape(value)}"></label>{shown}'
        )
    hint = "Ein Budget gilt für jeden Monat. Ein leeres Feld heißt: kein Budget."
    return f"<p><small>{hint}</small></p>{''.join(fields)}"


def _settings(view: View, csrf: str, typed: dict[str, str] | None) -> str:
    """One form, so that one button saves all of it."""
    sent = typed or {}
    ibans, shown_ibans = _values("ibans", "\n".join(view.own_ibans), sent)
    names, shown_names = _values("names", "\n".join(view.own_names), sent)
    form = (
        f'<form method="post" action="/settings">{_hidden(csrf, view.month)}'
        f"{_budgets(view, sent)}"
        f"{_area('ibans', 'Eigene IBANs, eine je Zeile', ibans)}{shown_ibans}"
        f"{_area('names', 'Eigene Namen, einer je Zeile', names)}{shown_names}"
        "<button>Speichern</button></form>"
    )
    return _fold("Einstellungen", form, typed is not None)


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
    typed: dict[str, str] | None = None,
    chosen: tuple[str, str] | None = None,
    pressed: str = "",
) -> str:
    """Without a view the page holds the message only.

    typed: what a refused settings form held, by field name, shown in place of
    what is stored.
    chosen: the same for a refused category form, as token and category.
    pressed: the booking whose button has to be pressed again; the list that
    holds it is unfolded if it is the one of what is not counted.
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
            + _not_counted(view, csrf, pressed)
            + _settings(view, csrf, typed)
        )
    return (
        '<!doctype html>\n<html lang="de">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>Unser Geld</title>\n<style>{_STYLE}</style>\n</head>\n<body>\n<main>\n"
        f"<header><b>Unser Geld</b>{choice}</header>\n{_notice(message)}{body}\n"
        "</main>\n</body>\n</html>\n"
    )
