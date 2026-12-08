# Switchyard views: design brief

Scope: the static HTML pages that `switchyard views` and `switchyard demo` write (overview, budgets, ledger,
breakers, traces, request page, daily report). Written 2026-12-05 after Shane looked at the Phase 3 pages and
said they look terrible. **Fake providers, illustrative prices. Not deployed.** Decisions D-118 onward.

## 1. Who looks at these pages, and what they need in ten seconds

| Reader (PRD section 2) | Page | The question the page must answer at a glance |
|---|---|---|
| Team lead with a budget | Budgets | How much of this month is spent, and how close am I to the soft and hard limits? |
| Finance reviewer | Ledger, Daily report | Does every total tie to entries, and which entry is which? |
| Platform owner | Breakers | When did a provider fail, when did the breaker open and close, and how many calls did it save? |
| App developer | Request page | Why did my request go where it went, what did each attempt cost, and which ledger lines prove it? |
| Hiring manager (the real reader of a portfolio piece) | Overview | What is this, is it honest about being a demo, and where do I click first? |

## 2. What is wrong today

1. Browser-default look: no page width, no header, nav is a row of underlined links with no current page.
2. Every table looks the same: heavy black grid lines, left-aligned numbers, no row banding. Wide tables run past
   the screen edge (the request page's attempts table scrolls the whole page sideways).
3. No hierarchy: the "Fake providers" label, the source line and the reconcile line all read at the same weight
   as the content. Section headings are only slightly bigger than body text.
4. Long values (the `sha256:` config version) stretch their table.

## 3. Direction

A quiet, finance-grade console: a navy header band that says Switchyard and where you are, a light grey page
with white tables, tabular figures aligned right, and the honesty label always first. It should look like a tool
a finance reviewer would trust, not a marketing page.

## 4. Constraints (unchanged, and tested)

- No JavaScript, no CDN, no web font, no image, no `url(`, no `@import` (D-079, Y6). System font stack only.
- Every colour comes from the palette data in `views/html.py`; every text pair is at least 4.5:1 and the focus
  outline at least 3:1 against the page (D-090, `tests/views/test_a11y.py`, unedited).
- The skip link stays the first element of `<body>` and the label paragraph the second (Y17, unedited test).
- Every digit stays inside its `data-src` element; template text holds no digit (D-081). The design changes
  markup only around those elements, never inside them.
- Pages stay byte-identical between `--case` and `--data-dir` (Y10) and deterministic (Y7). The committed
  example pages are regenerated and the CI drift step checks them.

## 5. Tokens

| Token | Value | Use |
|---|---|---|
| Ink | `#1b1f24` on page `#f4f6f9` | Body text |
| Header band | `#ffffff` on `#12263f` | Site header |
| Header link | `#d5e0ee` on `#12263f`; current page `#ffffff` on `#22456f` | Nav |
| Link | `#0b4f9c` | Links on white, grey and banded rows |
| Table head | `#1b1f24` on `#e8edf3` | Column and row headers |
| Table cell / band | white / `#f8fafc` | Rows, every other row banded |
| Rule | `#d4dbe4` | Table and section lines (decorative, not text) |
| Muted | `#4b5563` on page and on white | Captions, source line |
| Label | `#5a3b00` on `#fff3d1` | The honesty label |
| Banner | `#7d1010` on `#fdecec` | Reconcile differences |
| Focus | `#a84f00`, 3px outline | Keyboard focus |
| Focus in the header | `#ffc46b`, 3px outline, inset 3px | Keyboard focus on a nav tab: 9.72:1 on the navy band, 6.22:1 on the current tab (D-130) |

Type: system UI stack; body 15px / 1.5; h1 1.75rem; h2 1.15rem with a rule above; captions 0.78rem small caps
style (uppercase, letter-spaced, muted). Numbers use tabular figures (`font-variant-numeric: tabular-nums`).
Spacing on a 4px grid. Content width up to 1240px, 24px side padding (16px on a phone).

## 6. Components

- **Label strip**: full-width amber strip at the very top, small text. Stays the second body element.
- **Site header** (a `<nav class="site">`, since `header` is not in the closed tag list either): navy band with "Switchyard" and "Admin views", then the six pages as tabs; the current page
  is marked with `aria-current="page"` and a lighter tab. On a request page, "Traces" is current.
- **Page head**: h1, then the source line and the reconcile line in muted text. A reconcile difference keeps the
  red banner.
- **Tables**: white, light rules, header row tinted, every other row banded, cells padded 0.4rem 0.6rem. A cell that
  holds one number is right-aligned with tabular figures, in grids only (a two-column field and value table keeps
  values left-aligned). Header text wraps so most tables fit the width. A table still wider than the screen
  scrolls inside `main`, not the whole page: a wrapper `<div>` per table was tried and dropped, because the
  escaping test's closed list of tags (`tests/views/test_escaping.py`, unedited) has no `div` (D-119). Long
  values break only where they would overflow.
- **Section headings**: h2 with a rule above and space before, so each table group reads as a section.
- **Print**: header band and label print as plain text (ink on white, D-131); no banding.

## 7. Per page

| Page | Change beyond the shared components |
|---|---|
| Overview | Same blocks; the pages list reads as a short menu |
| Budgets | Wide table scrolls inside the page body (D-119); numbers right-aligned so spent, limits and remaining line up |
| Ledger | Row anchors `#L<seq>` keep working; banding makes long ledgers readable |
| Breakers | Timeline and counts tables right-align their counts |
| Request page | Attempts table scrolls inside the page body (D-119); config hash wraps anywhere (D-131) |
| Daily report | Numbers right-aligned so columns compare |

## 8. Not in this pass

Charts, summary stat tiles on the overview, a dark theme, status colour badges (status words stay printed, not
colour-coded: `test_status_words_are_printed_not_coloured`). Each needs either new numbers on a page (and so new
provenance rules) or script; each is a later row if wanted.

## 9. Done means

All existing view tests pass unedited; the example pages are regenerated; before and after screenshots of the
overview, budgets, breakers and a request page at 1280px and at phone width are checked by eye and sent to Shane.
