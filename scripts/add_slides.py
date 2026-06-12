"""
add_slides.py
-------------
Appends three slides to tasks/presentations/LLM EH-Skill.pptx:
  Slide 17 — New approach: Claude Code with full repo access
  Slide 18 — Docker eval results (20 bugs, sonnet) with per-category deltas
  Slide 19 — Next steps for improvement
"""

from pptx import Presentation
from pptx.util import Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE as PP_AUTO_SHAPE_TYPE

# ── Palette (matches existing slides) ─────────────────────────────────────────
RED   = RGBColor(0xDB, 0x1E, 0x2F)
PINK  = RGBColor(0xF9, 0xD4, 0xD7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK  = RGBColor(0x1A, 0x1A, 0x1A)
GRAY  = RGBColor(0x55, 0x55, 0x55)
GREEN = RGBColor(0x1A, 0x7A, 0x3C)

# ── Layout constants (EMU) ─────────────────────────────────────────────────────
SLIDE_W = 9144000
SLIDE_H = 5143500
SIDE_W  = 109728    # red sidebar
MARG_L  = 201168    # content left edge
MARG_T  = 109728

# ── Open file ─────────────────────────────────────────────────────────────────
prs = Presentation("tasks/presentations/LLM EH-Skill.pptx")
blank_layout = prs.slides[0].slide_layout


# ── Primitives ─────────────────────────────────────────────────────────────────

def _rect(slide, x, y, w, h, color):
    s = slide.shapes.add_shape(PP_AUTO_SHAPE_TYPE.RECTANGLE,
                                Emu(x), Emu(y), Emu(w), Emu(h))
    s.fill.solid()
    s.fill.fore_color.rgb = color
    s.line.fill.background()
    return s


def _text(slide, x, y, w, h, text, color=DARK, size=Pt(13), bold=False,
          align=PP_ALIGN.LEFT, wrap=True):
    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    tf = tb.text_frame
    tf.word_wrap = wrap
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.color.rgb = color
    run.font.size = size
    run.font.bold = bold
    return tb


def _bullets(slide, x, y, w, h, lines, size=Pt(12)):
    """lines: list of (text, bold, RGBColor)."""
    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    tf = tb.text_frame
    tf.word_wrap = True
    first = True
    for text, bold, color in lines:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        run = p.add_run()
        run.text = text
        run.font.color.rgb = color
        run.font.size = size
        run.font.bold = bold
    return tb


def _cell(slide, x, y, w, h, text, bg=WHITE, fg=DARK, size=Pt(12), bold=False,
          align=PP_ALIGN.LEFT):
    r = _rect(slide, x, y, w, h, bg)
    tf = r.text_frame
    tf.word_wrap = True
    tf.margin_left  = Emu(50000)
    tf.margin_right = Emu(50000)
    tf.margin_top   = Emu(18000)
    tf.margin_bottom = Emu(18000)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.color.rgb = fg
    run.font.size = size
    run.font.bold = bold
    return r


def _new_slide():
    slide = prs.slides.add_slide(blank_layout)
    _rect(slide, 0, 0, SIDE_W, SLIDE_H, RED)      # left sidebar
    return slide


def _title(slide, text, subtitle=None):
    _text(slide, MARG_L, MARG_T, 8686800, 502920, text, RED, Pt(24), bold=True)
    _rect(slide, MARG_L, 612648, 8741664, 41148, RED)   # separator line
    if subtitle:
        _text(slide, MARG_L, 690372, 8686800, 300000, subtitle, GRAY, Pt(11))


def _note(slide, text, y):
    _text(slide, 329184, y, 8503800, 280000, text, GRAY, Pt(11))


def _table(slide, y0, cell_h, cols, rows, size=Pt(12)):
    """
    cols: list of (x, w) tuples
    rows: list of list of (text, bg, fg, bold) tuples — one per col
    First row is treated as header (already coloured by caller via bg).
    """
    for ri, row in enumerate(rows):
        row_y = y0 + ri * cell_h
        for ci, (text, bg, fg, bold) in enumerate(row):
            x, w = cols[ci]
            _cell(slide, x, row_y, w, cell_h, text, bg, fg, size, bold)


# ══════════════════════════════════════════════════════════════════════════════
# Slide 17 — New Evaluation Approach: Claude Code Agent
# ══════════════════════════════════════════════════════════════════════════════

s17 = _new_slide()
_title(s17, "Evaluation Upgrade — Claude Code with Repo Access",
       "Same JSON output format  ·  Same LLM-as-judge grading  ·  Only context & tools change")

# ── Two-column layout ──────────────────────────────────────────────────────────
LEFT_X  = MARG_L
LEFT_W  = 4000000
RIGHT_X = 4450000
RIGHT_W = 4500000
HDR_Y   = 1020000
HDR_H   = 320000
BULL_Y  = 1360000
BULL_H  = 2800000

# "Before" column
_cell(s17, LEFT_X, HDR_Y, LEFT_W, HDR_H,
      "Before — Text Prompt Only", RED, WHITE, Pt(13), bold=True)

_bullets(s17, LEFT_X, BULL_Y, LEFT_W, BULL_H, [
    ("✗  Code snippet extracted from patch only",        False, DARK),
    ("",                                                  False, DARK),
    ("✗  No repository access, no tool use",             False, DARK),
    ("",                                                  False, DARK),
    ("✗  Single turn — model cannot explore context",    False, DARK),
    ("",                                                  False, DARK),
    ("✗  Cannot discover project-specific exceptions,",  False, DARK),
    ("    patterns or related files",                    False, DARK),
], size=Pt(12))

# Vertical divider
_rect(s17, 4250000, HDR_Y, 50000, BULL_H + HDR_H + 100000, PINK)

# "After" column
_cell(s17, RIGHT_X, HDR_Y, RIGHT_W, HDR_H,
      "After — Claude Code Agent", RED, WHITE, Pt(13), bold=True)

_bullets(s17, RIGHT_X, BULL_Y, RIGHT_W, BULL_H, [
    ("✓  Clone repo at FIX_SHA^ (buggy state)",         True,  GREEN),
    ("",                                                  False, DARK),
    ("✓  Full tools: Bash · Edit · Write",               True,  GREEN),
    ("",                                                  False, DARK),
    ("✓  Multi-turn: explores entire codebase",          True,  GREEN),
    ("",                                                  False, DARK),
    ("✓  Finds project-specific exceptions & patterns",  True,  GREEN),
    ("",                                                  False, DARK),
    ("✓  Model: haiku / sonnet / opus — resumable",      True,  GREEN),
], size=Pt(12))

_note(s17,
      "Docker containers: one per (bug, config) pair  ·  parallel execution  ·  "
      "install_ok signal filters setup failures",
      4500000)


# ══════════════════════════════════════════════════════════════════════════════
# Slide 18 — Docker Eval Results (20 bugs, claude-sonnet-4-6)
# ══════════════════════════════════════════════════════════════════════════════

s18 = _new_slide()
_title(s18, "Repair Results — Claude Code Agent  (20 bugs · sonnet · judge mode)",
       "20 bugs × 2 configs = 40 containers  ·  graded by claude-haiku-4-5 as judge")

# ── Overall metrics table ──────────────────────────────────────────────────────
# Columns: Metric | without_skill | with_skill | Δ
OV_COLS = [
    (MARG_L,   3500000),   # Metric
    (3701168,  1500000),   # without_skill
    (5201168,  1500000),   # with_skill
    (6701168,  1900000),   # Δ
]
OV_CELL_H = 330000
OV_Y0     = 980000

def delta_color(val):
    """Return GREEN for positive improvement (or neutral 0 for anti-pattern rate which is inverted)."""
    return GREEN

_table(s18, OV_Y0, OV_CELL_H, OV_COLS, [
    # Header row
    [("Metric",              RED, WHITE, True),
     ("without_skill",       RED, WHITE, True),
     ("with_skill",          RED, WHITE, True),
     ("Δ  (with − without)", RED, WHITE, True)],
    # Data rows
    [("Root cause identification", WHITE, DARK, False),
     ("35%",  WHITE, DARK,  False),
     ("55%",  WHITE, DARK,  False),
     ("+20 pp", WHITE, GREEN, True)],
    [("Fix pattern accuracy",      PINK,  DARK, False),
     ("10%",  PINK,  DARK,  False),
     ("10%",  PINK,  DARK,  False),
     ("  0 pp", PINK, GRAY, False)],
    [("Fix semantic correctness",  WHITE, DARK, False),
     ("10%",  WHITE, DARK,  False),
     ("15%",  WHITE, DARK,  False),
     ("+5 pp", WHITE, GREEN, True)],
    [("Anti-pattern rate  (↓ better)", PINK, DARK, False),
     ("30%",  PINK,  DARK,  False),
     ("50%",  PINK,  DARK,  False),
     ("+20 pp ↑ worse", PINK, RED, True)],
], size=Pt(12))

# ── Per-category table ─────────────────────────────────────────────────────────
# Columns: Root Cause (n) | rc_id Δ | fix_sem Δ | ap Δ
PC_Y0     = OV_Y0 + 5 * OV_CELL_H + 120000
PC_CELL_H = 270000
PC_COLS   = [
    (MARG_L,  3000000),   # Root Cause (n)
    (3201168, 1600000),   # rc_id Δ
    (4801168, 1600000),   # fix_sem Δ
    (6401168, 1900000),   # ap rate Δ
]

def pc_row(label, rc, sem, ap, alt=False):
    bg = PINK if alt else WHITE
    def dcolor(v):
        if "worse" in v or (v.startswith("+") and "ap" in label.lower()):
            return RED
        if v.startswith("+") and v != "  0 pp":
            return GREEN
        return GRAY
    return [
        (label,  bg, DARK,        False),
        (rc,     bg, GREEN if rc.startswith("+") and rc != "  0 pp" else GRAY, False),
        (sem,    bg, GREEN if sem.startswith("+") and sem != "  0 pp" else GRAY, False),
        (ap,     bg, RED   if "worse" in ap else GRAY, False),
    ]

_table(s18, PC_Y0, PC_CELL_H, PC_COLS, [
    [("Root Cause  (n)",          RED, WHITE, True),
     ("rc_id  Δ",                 RED, WHITE, True),
     ("fix_sem  Δ",               RED, WHITE, True),
     ("anti-pattern  Δ",          RED, WHITE, True)],
    pc_row("Unhandled Exception  (13)",           "+23 pp", "  0 pp", "+15 pp ↑ worse",  alt=False),
    pc_row("Incorrect Re-raising  (2)",           "+50 pp", "  0 pp", "  0 pp",           alt=True),
    pc_row("Missing Raise Condition  (2)",        "  0 pp", "+50 pp", "+50 pp ↑ worse",  alt=False),
    pc_row("Incorrect Handling Action  (2)",      "  0 pp", "  0 pp", "  0 pp",           alt=True),
    pc_row("Improper Exception Message  (1)",     "  0 pp", "  0 pp", "+100 pp ↑ worse", alt=False),
], size=Pt(11))


# ══════════════════════════════════════════════════════════════════════════════
# Slide 19 — Next Steps for Improvement
# ══════════════════════════════════════════════════════════════════════════════

s19 = _new_slide()
_title(s19, "Next Steps for Improvement")

steps = [
    ("1",
     "Strengthen anti-pattern guardrails in SKILL.md",
     "Add explicit examples of what NOT to do inside except blocks: bare pass, "
     "bare except, swallowing without re-raise. Anti-pattern rate is +20 pp worse "
     "with skill — over-application of add-exception-handling pattern."),
    ("2",
     "Scale to 40–50 bugs",
     "292 bugs available in the judge dataset. Current per-category counts (n=1–2) "
     "are too small for reliable signal. Targeting 40+ gives ≥5 bugs per major category."),
    ("3",
     "Tune fix-pattern & semantic grader",
     "Fix pattern accuracy is 0 pp lift even after loosening the criterion. "
     "Audit borderline grades manually; consider a 'plausibility' sub-metric "
     "separate from exact-match with maintainer's architectural choice."),
    ("4",
     "Per-category skill tuning",
     "Anti-pattern introduction concentrated in Unhandled Exception (+15 pp). "
     "Add targeted worked examples showing safe except-block patterns for that category."),
    ("5",
     "Investigate fix pattern metric",
     "Most fixes identify the right root cause but apply a different (often valid) "
     "fix pattern. Consider decoupling 'approach matches' from 'fix is correct'."),
]

STEP_Y0 = 820000
STEP_H  = 800000
NUM_W   = 300000
NUM_X   = MARG_L
HDG_X   = MARG_L + NUM_W + 50000
HDG_W   = 8200000

for i, (num, heading, body) in enumerate(steps):
    y = STEP_Y0 + i * STEP_H
    # Number circle
    _cell(s19, NUM_X, y, NUM_W, 270000, num, RED, WHITE, Pt(14), bold=True,
          align=PP_ALIGN.CENTER)
    # Heading
    _text(s19, HDG_X, y, HDG_W, 280000, heading, DARK, Pt(13), bold=True)
    # Body
    _text(s19, HDG_X, y + 280000, HDG_W, 450000, body, GRAY, Pt(11))


# ── Save ───────────────────────────────────────────────────────────────────────
out = "tasks/presentations/LLM EH-Skill.pptx"
prs.save(out)
print(f"Saved → {out}  ({len(prs.slides)} slides total)")
