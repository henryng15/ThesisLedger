#!/usr/bin/env python3
"""Build the 10-minute project presentation.

Writes docs-local/ThesisLedger_Presentation.pptx. Speaker notes are embedded in
the deck and also rendered separately by generate_sprint_today_pdf.py from
docs-local/PRESENTATION_SCRIPT.md.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs-local" / "ThesisLedger_Presentation.pptx"

NAVY = RGBColor(0x1A, 0x36, 0x5D)
SLATE = RGBColor(0x2D, 0x37, 0x48)
MUTED = RGBColor(0x64, 0x74, 0x8B)
ACCENT = RGBColor(0x2B, 0x6C, 0xB0)
GREEN = RGBColor(0x27, 0x67, 0x49)
AMBER = RGBColor(0xB7, 0x79, 0x1F)
LIGHT = RGBColor(0xED, 0xF2, 0xF7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

HEAD_FONT = "Calibri Light"
BODY_FONT = "Calibri"
MONO_FONT = "Consolas"

W, H = Inches(13.333), Inches(7.5)


def new_deck() -> Presentation:
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    return prs


def blank(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def rect(slide, x, y, w, h, fill=None, line=None):
    from pptx.enum.shapes import MSO_SHAPE

    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(1)
    shp.shadow.inherit = False
    return shp


def text(slide, x, y, w, h, runs, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.0):
    """runs: list of (string, size, bold, colour, font) or (string, size, bold, colour)."""
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0

    first = True
    for item in runs:
        s, size, bold, colour = item[:4]
        font_name = item[4] if len(item) > 4 else BODY_FONT
        para = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        para.alignment = align
        para.line_spacing = spacing
        if s == "":
            para.space_after = Pt(6)
            continue
        r = para.add_run()
        r.text = s
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = colour
        r.font.name = font_name
    return box


def header(slide, title, kicker=None):
    rect(slide, 0, 0, W, Inches(1.15), fill=NAVY)
    if kicker:
        text(slide, Inches(0.7), Inches(0.18), Inches(11), Inches(0.3),
             [(kicker.upper(), 11, True, RGBColor(0x9A, 0xB8, 0xD8))])
        text(slide, Inches(0.7), Inches(0.46), Inches(11.9), Inches(0.55),
             [(title, 26, False, WHITE, HEAD_FONT)])
    else:
        text(slide, Inches(0.7), Inches(0.3), Inches(11.9), Inches(0.6),
             [(title, 28, False, WHITE, HEAD_FONT)], anchor=MSO_ANCHOR.MIDDLE)


def footer(slide, n):
    text(slide, Inches(12.2), Inches(6.95), Inches(0.8), Inches(0.3),
         [(str(n), 11, False, MUTED)], align=PP_ALIGN.RIGHT)


def notes(slide, body):
    slide.notes_slide.notes_text_frame.text = body


def bullets(slide, x, y, w, items, size=16, gap=0.46):
    """items: list of (bold_lead, rest) — lead is emphasised."""
    for i, (lead, rest) in enumerate(items):
        yy = y + Inches(gap * i)
        rect(slide, x, yy + Inches(0.09), Inches(0.075), Inches(0.16), fill=ACCENT)
        runs = [(lead, size, True, SLATE)]
        box = slide.shapes.add_textbox(x + Inches(0.28), yy, w, Inches(0.42))
        tf = box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_top = tf.margin_bottom = 0
        p = tf.paragraphs[0]
        r = p.add_run(); r.text = lead
        r.font.size = Pt(size); r.font.bold = True
        r.font.color.rgb = SLATE; r.font.name = BODY_FONT
        if rest:
            r2 = p.add_run(); r2.text = " " + rest
            r2.font.size = Pt(size); r2.font.bold = False
            r2.font.color.rgb = MUTED; r2.font.name = BODY_FONT


def table(slide, x, y, w, rows, col_w, header_row=True, size=13):
    n_rows, n_cols = len(rows), len(rows[0])
    row_h = Inches(0.42)
    tbl = slide.shapes.add_table(n_rows, n_cols, x, y, w, row_h * n_rows).table
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Emu(int(cw * 914400))
    for i, row in enumerate(rows):
        tbl.rows[i].height = row_h
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.text = ""
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.12)
            cell.fill.solid()
            if header_row and i == 0:
                cell.fill.fore_color.rgb = NAVY
            else:
                cell.fill.fore_color.rgb = WHITE if i % 2 else LIGHT
            p = cell.text_frame.paragraphs[0]
            r = p.add_run(); r.text = str(val)
            r.font.size = Pt(size)
            r.font.name = BODY_FONT
            r.font.bold = header_row and i == 0
            r.font.color.rgb = WHITE if (header_row and i == 0) else SLATE
    return tbl


def stat(slide, x, y, w, value, label, colour=ACCENT):
    rect(slide, x, y, w, Inches(1.5), fill=LIGHT)
    rect(slide, x, y, Inches(0.06), Inches(1.5), fill=colour)
    text(slide, x + Inches(0.3), y + Inches(0.22), w - Inches(0.5), Inches(0.6),
         [(value, 32, True, colour, HEAD_FONT)])
    text(slide, x + Inches(0.3), y + Inches(0.92), w - Inches(0.5), Inches(0.45),
         [(label, 12, False, MUTED)])


def flow(slide, y, steps, box_w=2.05, gap=0.28, size=12):
    from pptx.enum.shapes import MSO_SHAPE

    total = len(steps) * box_w + (len(steps) - 1) * gap
    x = (13.333 - total) / 2
    for i, (title, sub) in enumerate(steps):
        bx = Inches(x + i * (box_w + gap))
        rect(slide, bx, y, Inches(box_w), Inches(1.15), fill=WHITE, line=ACCENT)
        text(slide, bx + Inches(0.12), y + Inches(0.16), Inches(box_w - 0.24), Inches(0.4),
             [(title, size + 1, True, NAVY)], align=PP_ALIGN.CENTER)
        text(slide, bx + Inches(0.12), y + Inches(0.6), Inches(box_w - 0.24), Inches(0.45),
             [(sub, size - 2, False, MUTED)], align=PP_ALIGN.CENTER)
        if i < len(steps) - 1:
            ax = bx + Inches(box_w + 0.06)
            arrow = slide.shapes.add_shape(
                MSO_SHAPE.RIGHT_ARROW, ax, y + Inches(0.47), Inches(gap - 0.12), Inches(0.2))
            arrow.fill.solid(); arrow.fill.fore_color.rgb = ACCENT
            arrow.line.fill.background(); arrow.shadow.inherit = False


def build() -> None:
    prs = new_deck()
    n = 0

    # 1 — title -------------------------------------------------------------
    s = blank(prs)
    rect(s, 0, 0, W, H, fill=NAVY)
    rect(s, Inches(0.9), Inches(2.55), Inches(1.1), Inches(0.06), fill=RGBColor(0x63, 0xB3, 0xED))
    text(s, Inches(0.9), Inches(1.75), Inches(11), Inches(0.7),
         [("ThesisLedger", 52, False, WHITE, HEAD_FONT)])
    text(s, Inches(0.9), Inches(2.85), Inches(11), Inches(0.9),
         [("Verifying investment theses against SEC filings", 22, False,
           RGBColor(0xBE, 0xD5, 0xEC))])
    text(s, Inches(0.9), Inches(4.3), Inches(11), Inches(1.2),
         [("Retrieval-augmented claim verification with enforced citations", 15, False,
           RGBColor(0x9A, 0xB8, 0xD8)),
          ("Django · Celery · pgvector · LangChain · Ollama · Next.js", 13, False,
           RGBColor(0x7C, 0x9C, 0xC0), MONO_FONT)], spacing=1.6)
    notes(s, "[0:00-0:20]\n\nGood morning. I'm presenting ThesisLedger — a system that takes an "
             "investment thesis written in plain English and checks it, claim by claim, against "
             "what a company actually filed with the SEC.\n\nI'll cover the problem, a walkthrough "
             "of the system, the three design decisions that shaped it, and honest evaluation "
             "numbers.")

    # 2 — problem -----------------------------------------------------------
    n += 1; s = blank(prs); header(s, "An investment thesis is an assertion, not evidence", "The problem")
    rect(s, Inches(0.7), Inches(1.6), Inches(11.9), Inches(1.25), fill=LIGHT)
    rect(s, Inches(0.7), Inches(1.6), Inches(0.06), Inches(1.25), fill=AMBER)
    text(s, Inches(1.05), Inches(1.9), Inches(11.2), Inches(0.8),
         [('"Apple\'s services business will keep outgrowing hardware, and the shift in '
           'revenue mix will expand gross margin."', 17, False, SLATE)])
    bullets(s, Inches(0.7), Inches(3.3), Inches(11.6), [
        ("Confident, specific, and completely unverified.", "The claim may be right — nothing here shows it."),
        ("The evidence exists, but it is buried.", "A single 10-K is 200,000+ words of prose, tables and footnotes."),
        ("Checking by hand does not scale.", "One analyst, one filing, one afternoon — per thesis."),
        ("Asking a chatbot is worse.", "A fluent answer with a plausible but fabricated quote is harder to catch than no answer."),
    ], size=16, gap=0.62)
    footer(s, n)
    notes(s, "[0:20-1:15]\n\nHere's a typical investment thesis. It's confident and specific — and "
             "entirely unverified.\n\nThe evidence to check it does exist: companies file it with the "
             "SEC. But one 10-K runs past two hundred thousand words, so checking a thesis by hand "
             "is an afternoon's work per filing.\n\nThe obvious shortcut — paste it into a chatbot — "
             "is actually the worst option. You get a fluent answer with a citation that looks real. "
             "A wrong answer that sounds right is more dangerous than no answer at all.\n\nThat "
             "framing drove the whole design: the hard problem is not generating an answer, it's "
             "making the answer checkable.")

    # 3 — what it does ------------------------------------------------------
    n += 1; s = blank(prs); header(s, "Decompose, retrieve, verify", "What ThesisLedger does")
    flow(s, Inches(1.75), [
        ("Thesis", "free-text paragraph"),
        ("Claims", "≤5 testable statements"),
        ("Retrieval", "top-k filing passages"),
        ("Verdict", "supported / contradicted / insufficient"),
        ("Citation", "verbatim quote + source link"),
    ], box_w=2.2, gap=0.3)
    rect(s, Inches(0.7), Inches(3.5), Inches(11.9), Inches(1.5), fill=LIGHT)
    rect(s, Inches(0.7), Inches(3.5), Inches(0.06), Inches(1.5), fill=GREEN)
    text(s, Inches(1.05), Inches(3.75), Inches(11.2), Inches(1.1),
         [("The rule that defines the product", 14, True, GREEN),
          ("Any verdict other than “insufficient evidence” must carry a quote found "
           "verbatim in a real filing passage. If the quote cannot be verified, the verdict is "
           "downgraded — never fabricated.", 15, False, SLATE)], spacing=1.35)
    text(s, Inches(0.7), Inches(5.35), Inches(11.9), Inches(0.6),
         [("The system is allowed to say “I don’t know”. It is not allowed to make "
           "something up.", 16, True, NAVY)])
    footer(s, n)
    notes(s, "[1:15-2:00]\n\nThe pipeline has five stages. A thesis paragraph becomes at most five "
             "testable claims. Each claim is embedded and matched against passages from that "
             "company's filings. The model returns a verdict, and — critically — a quote.\n\nThat "
             "green box is the rule the whole product rests on. Any verdict other than "
             "'insufficient evidence' must carry a quote we found character-for-character in a real "
             "filing. If we can't verify the quote, we downgrade the verdict rather than ship a "
             "fabricated citation.\n\nThe system is allowed to say 'I don't know'. It is not allowed "
             "to make something up. I'll come back to this — it's where the interesting bug was.")

    # 4 — user journey ------------------------------------------------------
    n += 1; s = blank(prs); header(s, "What the analyst actually does", "User journey")
    steps = [
        ("1", "Select a company", "Five companies indexed: AAPL, MSFT, NVDA, V, XOM — one 10-K each."),
        ("2", "Write the thesis", "Free text. No structure, no keywords, no query syntax."),
        ("3", "Review generated claims", "The model proposes; the analyst edits, deletes, approves. Human stays in control."),
        ("4", "Run the analysis", "Returns a job id immediately. Progress bar tracks claims as they finish."),
        ("5", "Read the evidence", "Each verdict shows its quote and links to the exact filing section on sec.gov."),
    ]
    for i, (num, title, sub) in enumerate(steps):
        y = Inches(1.55 + i * 1.06)
        rect(s, Inches(0.7), y, Inches(0.62), Inches(0.62), fill=NAVY)
        text(s, Inches(0.7), y + Inches(0.13), Inches(0.62), Inches(0.4),
             [(num, 18, True, WHITE, HEAD_FONT)], align=PP_ALIGN.CENTER)
        text(s, Inches(1.55), y + Inches(0.02), Inches(10.9), Inches(0.35),
             [(title, 17, True, SLATE)])
        text(s, Inches(1.55), y + Inches(0.38), Inches(10.9), Inches(0.4),
             [(sub, 13, False, MUTED)])
    footer(s, n)
    notes(s, "[2:00-2:55]\n\nFive steps. Pick a company — we've indexed five, one 10-K each, across "
             "tech, financials and energy.\n\nWrite the thesis as free text. No query syntax.\n\nStep "
             "three matters: the model proposes claims, the analyst edits and approves them. The "
             "human decides what gets checked. This is a research tool, not an oracle.\n\nThen run "
             "the analysis. It returns immediately with a job id and the UI polls — I'll explain why "
             "in a moment.\n\nFinally the evidence: every verdict carries its quote and a link to "
             "the exact section on sec.gov, so you can click through and confirm it yourself.")


    # 5 — architecture ------------------------------------------------------
    n += 1; s = blank(prs); header(s, "Six services, one command", "Architecture")
    rows = [
        ["Layer", "Component", "Responsibility"],
        ["Interface", "Next.js frontend", "Thesis entry, claim review, polling, evidence cards"],
        ["API", "Django REST", "Validation, persistence, job creation — never blocks on the model"],
        ["Queue", "Redis + Celery", "Carries multi-minute work off the request path"],
        ["Storage", "PostgreSQL + pgvector", "Filings, chunks, 768-dim embeddings, evidence"],
        ["Inference", "Ollama", "llama3.2:3b for reasoning, nomic-embed-text for vectors"],
        ["Orchestration", "LangChain / LangGraph", "Retrieve, classify, verify as composable steps"],
    ]
    table(s, Inches(0.7), Inches(1.55), Inches(11.9), rows, [1.5, 2.6, 7.8], size=13)
    text(s, Inches(0.7), Inches(4.9), Inches(11.9), Inches(1.2),
         [("Everything runs from a single docker compose file. The model can stay local or move "
           "to a small VM reached over an SSH tunnel — the only change is one environment "
           "variable.", 15, False, MUTED)], spacing=1.3)
    text(s, Inches(0.7), Inches(5.95), Inches(11.9), Inches(0.5),
         [("No API keys. No per-token cost. Runs offline.", 17, True, GREEN)])
    footer(s, n)
    notes(s, "[2:55-4:00]\n\nSix services. The frontend handles thesis entry and evidence display. "
             "Django validates and persists but never waits on the model. Redis and Celery carry the "
             "slow work. Postgres with the pgvector extension stores filings, chunks and their "
             "embeddings — one datastore, not two, because evidence rows need to join back to chunks "
             "anyway.\n\nOllama runs both models locally. LangChain composes the retrieve-classify-"
             "verify steps.\n\nThe whole thing is one docker compose command. Everything is "
             "self-hosted: no API keys, no per-token billing, and it runs with no internet at all "
             "once the filings are indexed. For a project handling financial research, keeping the "
             "data on your own machine is a feature, not just a cost saving.")

    # 6 — pipeline ----------------------------------------------------------
    n += 1; s = blank(prs); header(s, "How one claim becomes one verdict", "The RAG pipeline")
    steps = [
        ("Embed the claim", "nomic-embed-text turns the claim into a 768-dimension vector."),
        ("Search pgvector", "Cosine distance against 1,330 indexed passages, scoped to that company. Top 5 returned."),
        ("Classify", "llama3.2:3b sees only those five passages and must return a verdict, an explanation and a quote."),
        ("Verify the quote", "Exact substring match against the retrieved chunks. No match — including an empty quote — downgrades the verdict."),
        ("Persist", "Evidence row links claim to chunk to filing, so the UI can deep-link to sec.gov."),
    ]
    for i, (title, sub) in enumerate(steps):
        y = Inches(1.6 + i * 1.02)
        rect(s, Inches(0.7), y, Inches(0.5), Inches(0.5),
             fill=GREEN if i == 3 else ACCENT)
        text(s, Inches(0.7), y + Inches(0.08), Inches(0.5), Inches(0.35),
             [(str(i + 1), 15, True, WHITE)], align=PP_ALIGN.CENTER)
        text(s, Inches(1.4), y + Inches(0.0), Inches(11.1), Inches(0.32),
             [(title, 16, True, GREEN if i == 3 else SLATE)])
        text(s, Inches(1.4), y + Inches(0.34), Inches(11.1), Inches(0.5),
             [(sub, 13, False, MUTED)])
    text(s, Inches(0.7), Inches(6.75), Inches(11.9), Inches(0.4),
         [("Step 4 is the difference between a research tool and a plausible-sounding "
           "text generator.", 14, True, GREEN)])
    footer(s, n)
    notes(s, "[4:00-5:05]\n\nFive steps per claim. Embed the claim into a 768-dimension vector. "
             "Search pgvector by cosine distance, scoped to that company, take the top five "
             "passages.\n\nThe model then sees only those five passages — nothing else. It must "
             "return a verdict, an explanation, and a quote.\n\nStep four is the one that matters. "
             "We take the quote and do an exact substring match against the passages we actually "
             "retrieved. If it doesn't match — or if the model returned no quote at all — we "
             "downgrade the verdict to 'insufficient evidence'.\n\nThe model does not get to assert "
             "something we cannot point at. That single check is the difference between a research "
             "tool and a plausible-sounding text generator.")

    # 7 — the bug -----------------------------------------------------------
    n += 1; s = blank(prs); header(s, "The bug that changed the numbers", "Design decision 1 — citation integrity")
    text(s, Inches(0.7), Inches(1.45), Inches(11.9), Inches(0.4),
         [("The verification step originally read:", 15, False, MUTED)])
    rect(s, Inches(0.7), Inches(1.9), Inches(11.9), Inches(0.95), fill=RGBColor(0xF7, 0xFA, 0xFC),
         line=RGBColor(0xCB, 0xD5, 0xE0))
    text(s, Inches(1.0), Inches(2.12), Inches(11.3), Inches(0.6),
         [('if result.status != "insufficient_evidence" and result.quote:', 15, False, SLATE, MONO_FONT),
          ("        # verify the quote appears in a chunk, else downgrade", 13, False, MUTED, MONO_FONT)],
         spacing=1.25)
    bullets(s, Inches(0.7), Inches(3.25), Inches(11.6), [
        ("An empty quote skipped verification entirely.", "The check only caught fabricated quotes, never missing ones."),
        ("Four of five “supported” verdicts carried no citation at all.", "They passed through as supported anyway."),
        ("Reported accuracy was 66.7%.", "It was measuring the wrong thing."),
    ], size=15, gap=0.58)
    rect(s, Inches(0.7), Inches(5.25), Inches(11.9), Inches(1.25), fill=LIGHT)
    rect(s, Inches(0.7), Inches(5.25), Inches(0.06), Inches(1.25), fill=GREEN)
    text(s, Inches(1.05), Inches(5.5), Inches(11.2), Inches(0.9),
         [("After the fix, accuracy fell to 40% — and that is the number I trust.", 17, True, GREEN),
          ("It measures how often the system can actually prove what it claims. The rule is now "
           "covered by dedicated tests.", 14, False, SLATE)], spacing=1.3)
    footer(s, n)
    notes(s, "[5:05-6:10]\n\nThis is the most interesting thing I found, and it came out of the "
             "evaluation rather than from testing.\n\nThe verification step had a subtle flaw. Look "
             "at the condition: it only ran when a quote was present. So if the model returned an "
             "empty quote, verification was skipped entirely and the verdict stood.\n\nIt caught "
             "fabricated quotes — the failure I designed for — but not missing ones, which turned out "
             "to be far more common. Four of five 'supported' verdicts had no citation whatsoever.\n"
             "\nThe headline accuracy was 66.7%, but it was measuring the wrong thing: it counted "
             "verdicts that the product's own rules should have rejected.\n\nAfter the fix, accuracy "
             "dropped to 40%. That's the number I trust, because it measures how often the system can "
             "actually prove what it says. A lower honest number beats a higher meaningless one.")

    # 8 — async + cache -----------------------------------------------------
    n += 1; s = blank(prs); header(s, "Latency forced the architecture", "Design decisions 2 and 3")
    text(s, Inches(0.7), Inches(1.45), Inches(5.6), Inches(0.4),
         [("Asynchronous by necessity", 18, True, NAVY)])
    bullets(s, Inches(0.7), Inches(1.95), Inches(5.4), [
        ("171s median per claim.", "CPU inference, no GPU."),
        ("10–20 minutes for a 5-claim thesis.", "Cold."),
        ("No HTTP request survives that.", "So none of them wait."),
        ("Both LLM steps run in Celery.", "API returns a job id; the UI polls."),
    ], size=14, gap=0.62)
    text(s, Inches(7.0), Inches(1.45), Inches(5.6), Inches(0.4),
         [("Cache-aside on identical work", 18, True, NAVY)])
    bullets(s, Inches(7.0), Inches(1.95), Inches(5.4), [
        ("Same thesis, same company, same answer.", "The pipeline is deterministic."),
        ("Re-running costs 10+ minutes of CPU.", "For a result we already have."),
        ("Keyed on hash(thesis + ticker).", "Redis first, database as fallback."),
        ("Repeat requests return instantly.", "This is what makes a live demo viable."),
    ], size=14, gap=0.62)
    rect(s, Inches(0.7), Inches(5.5), Inches(11.9), Inches(1.1), fill=LIGHT)
    rect(s, Inches(0.7), Inches(5.5), Inches(0.06), Inches(1.1), fill=AMBER)
    text(s, Inches(1.05), Inches(5.72), Inches(11.2), Inches(0.8),
         [("A performance finding worth the whole exercise", 13, True, AMBER),
          ("LangChain’s structured-output mode on Ollama measured 522s per classification versus "
           "78s for the same prompt in plain JSON — schema-constrained decoding cost roughly 7×, "
           "and produced worse verdicts.", 14, False, SLATE)], spacing=1.3)
    footer(s, n)
    notes(s, "[6:10-7:10]\n\nTwo decisions, both driven by measurement rather than preference.\n\n"
             "First: latency. A single claim takes 171 seconds at the median on CPU. A five-claim "
             "thesis is 10 to 20 minutes cold. No HTTP request survives that, so none of them wait — "
             "both LLM steps run in Celery workers and the API returns a job id immediately.\n\n"
             "Second: caching. The pipeline is deterministic, so the same thesis on the same company "
             "gives the same answer. Re-running costs ten minutes of CPU for a result we already "
             "have. We key on a hash of thesis text plus ticker, check Redis first, fall back to the "
             "database. That's what makes a live demo viable at all.\n\nOne finding worth "
             "highlighting: LangChain's structured-output mode on Ollama took 522 seconds per "
             "classification. The same prompt in plain JSON mode took 78. Seven times slower, and it "
             "gave worse answers. Measuring the framework rather than trusting it was worth an hour.")

    # 9 — tech stack --------------------------------------------------------
    n += 1; s = blank(prs); header(s, "Why each piece is there", "Tech stack")
    rows = [
        ["Choice", "Rationale", "Alternative rejected"],
        ["pgvector inside Postgres", "6k chunks does not justify a second datastore; evidence joins to chunks anyway", "Pinecone, Weaviate"],
        ["Celery + Redis", "Multi-minute inference cannot run inside a request", "Synchronous endpoints"],
        ["Ollama, self-hosted", "No key, no per-token cost, runs offline; provider is swappable", "OpenAI / Anthropic API"],
        ["LangChain + LangGraph", "Composable retrieve → classify → verify steps", "Hand-rolled prompt chains"],
        ["Next.js + TypeScript", "Typed API client shared with the contract; polling UI", "Server-rendered templates"],
        ["Docker Compose", "One command reproduces the whole environment", "Manual local setup"],
    ]
    table(s, Inches(0.7), Inches(1.55), Inches(11.9), rows, [3.1, 5.9, 2.9], size=12)
    text(s, Inches(0.7), Inches(5.1), Inches(11.9), Inches(1.0),
         [("Kubernetes manifests exist to demonstrate horizontal worker scaling — three replicas "
           "consuming the same queue — but Compose is the deployment target. The k8s work proves "
           "the workers are stateless, not that the project needs a cluster.", 14, False, MUTED)],
         spacing=1.3)
    footer(s, n)
    notes(s, "[7:10-7:55]\n\nBriefly, why each piece.\n\npgvector lives inside Postgres because "
             "six thousand chunks doesn't justify running a second database, and evidence rows have "
             "to join back to chunks anyway.\n\nCelery and Redis because multi-minute inference "
             "can't sit in a request.\n\nOllama self-hosted: no key, no per-token cost, and it "
             "works offline. The provider is swappable through one environment variable if we want a "
             "hosted model later.\n\nThere are Kubernetes manifests, and I want to be honest about "
             "them: they demonstrate that the workers are stateless by scaling to three replicas on "
             "the same queue. They are not the deployment target. Compose is. I'd rather show the "
             "property than pretend the project needs a cluster.")

    # 10 — results ----------------------------------------------------------
    n += 1; s = blank(prs); header(s, "Measured on the real pipeline", "Evaluation")
    text(s, Inches(0.7), Inches(1.35), Inches(11.9), Inches(0.35),
         [("15 hand-labelled claims across 5 companies, balanced across the three verdicts. "
           "Nothing simulated.", 14, False, MUTED)])
    stat(s, Inches(0.7), Inches(1.9), Inches(2.75), "40%", "Classification accuracy", AMBER)
    stat(s, Inches(3.65), Inches(1.9), Inches(2.75), "100%", "Quote verification rate", GREEN)
    stat(s, Inches(6.6), Inches(1.9), Inches(2.75), "100%", "Retrieval hit rate @5", GREEN)
    stat(s, Inches(9.55), Inches(1.9), Inches(3.05), "171s", "Median latency per claim", ACCENT)
    rows = [
        ["Verdict", "Precision", "Recall", "F1", "Reading"],
        ["supported", "1.00", "0.20", "0.33", "Never wrong when it commits — but rarely commits"],
        ["contradicted", "0.00", "0.00", "0.00", "A 3B model will not assert a contradiction"],
        ["insufficient_evidence", "0.36", "1.00", "0.53", "Everything uncertain lands here"],
    ]
    table(s, Inches(0.7), Inches(3.85), Inches(11.9), rows, [2.5, 1.3, 1.1, 1.0, 6.0], size=13)
    text(s, Inches(0.7), Inches(6.2), Inches(11.9), Inches(0.5),
         [("Retrieval is not the bottleneck — the right passages were in the prompt. "
           "The model failed to use them.", 15, True, NAVY)])
    footer(s, n)
    notes(s, "[7:55-8:45]\n\nFifteen hand-labelled claims across five companies, balanced across "
             "the three verdicts. Every number here comes from the real pipeline.\n\nAccuracy is "
             "40%. Quote verification is 100% — every verdict that committed carried a real, "
             "verifiable citation. Retrieval hit rate is 100%.\n\nThe per-verdict table is where "
             "the story is. Precision on 'supported' is 1.00 with recall of 0.20: when it commits "
             "it's never wrong, but it rarely commits. 'Contradicted' is zero across the board — a "
             "three-billion-parameter model simply will not assert that a filing contradicts "
             "something.\n\nThe key line is at the bottom. Retrieval isn't the bottleneck. The right "
             "passages were in the prompt. The model failed to use them. That tells me exactly where "
             "to spend the next hour.")

    # 11 — honest read ------------------------------------------------------
    n += 1; s = blank(prs); header(s, "Safe, not yet accurate", "What the numbers mean")
    rect(s, Inches(0.7), Inches(1.5), Inches(5.8), Inches(2.3), fill=LIGHT)
    rect(s, Inches(0.7), Inches(1.5), Inches(0.06), Inches(2.3), fill=GREEN)
    text(s, Inches(1.05), Inches(1.75), Inches(5.2), Inches(1.9),
         [("What works", 17, True, GREEN),
          ("Every claim it commits to is backed by a verbatim quote from a real filing. "
           "Zero fabricated citations across the whole evaluation. The guarantee holds under "
           "measurement, not just in the design doc.", 14, False, SLATE)], spacing=1.35)
    rect(s, Inches(6.8), Inches(1.5), Inches(5.8), Inches(2.3), fill=LIGHT)
    rect(s, Inches(6.8), Inches(1.5), Inches(0.06), Inches(2.3), fill=AMBER)
    text(s, Inches(7.15), Inches(1.75), Inches(5.2), Inches(1.9),
         [("What does not", 17, True, AMBER),
          ("Nine of fifteen claims collapsed to “insufficient evidence” when the filing did "
           "address them. The model paraphrases instead of quoting, and the citation rule then "
           "correctly rejects it.", 14, False, SLATE)], spacing=1.35)
    text(s, Inches(0.7), Inches(4.15), Inches(11.9), Inches(0.4),
         [("Highest-return next steps", 17, True, NAVY)])
    bullets(s, Inches(0.7), Inches(4.65), Inches(11.6), [
        ("Move to an 8B model.", "The failures are reasoning and instruction-following failures; both scale with model size."),
        ("Extract the quote as a separate call.", "Stop asking a 3B model to reason and copy verbatim in one shot."),
        ("Fix chunk boundaries.", "Chunks currently start mid-word, which degrades both retrieval and quoting."),
        ("Normalise before matching.", "Whitespace and unicode dashes fail exact matching and cost real verdicts."),
    ], size=14, gap=0.55)
    footer(s, n)
    notes(s, "[8:45-9:30]\n\nSo: safe, not yet accurate.\n\nWhat works — every claim it commits "
             "to is backed by a real quote. Zero fabricated citations across the entire evaluation. "
             "The guarantee holds under measurement, which is different from holding in a design "
             "document.\n\nWhat doesn't — nine of fifteen claims collapsed to 'insufficient "
             "evidence' when the filing did address them. The model paraphrases instead of quoting, "
             "and the citation rule correctly rejects it. The rule is doing its job; the model is the "
             "weak link.\n\nThe fixes are ordered by expected return. A larger model is first "
             "because the failures are reasoning failures. Splitting quote extraction into its own "
             "call is second. Then chunk boundaries — they currently start mid-word, which hurts both "
             "retrieval and quoting. And normalising whitespace before matching would recover "
             "verdicts we're losing to a unicode dash.")

    # 12 — engineering ------------------------------------------------------
    n += 1; s = blank(prs); header(s, "What the process produced", "Engineering")
    stat(s, Inches(0.7), Inches(1.55), Inches(2.75), "38", "Tests, all passing", GREEN)
    stat(s, Inches(3.65), Inches(1.55), Inches(2.75), "1,330", "Indexed filing passages", ACCENT)
    stat(s, Inches(6.6), Inches(1.55), Inches(2.75), "7", "Real defects found", AMBER)
    stat(s, Inches(9.55), Inches(1.55), Inches(3.05), "1 cmd", "To reproduce the stack", ACCENT)
    text(s, Inches(0.7), Inches(3.4), Inches(11.9), Inches(0.4),
         [("Defects that only running the system could reveal", 17, True, NAVY)])
    bullets(s, Inches(0.7), Inches(3.9), Inches(11.6), [
        ("The SEC downloader never worked.", "It fetched XBRL numeric facts, which the HTML-parsing ingestion could never consume."),
        ("Two ingestion apps were missing from INSTALLED_APPS.", "The ingestion command did not exist; that path had never run."),
        ("The analyze endpoint returned 500 whenever Redis was down.", "It caught ImportError but not the broker error."),
        ("Celery hung every request for 20 seconds before failing.", "Result-backend retries: fixed to 2.8 seconds."),
        ("The test suite would create a database wherever .env pointed.", "Including production. Now pinned to a local instance."),
    ], size=14, gap=0.55)
    footer(s, n)
    notes(s, "[9:30-9:50]\n\nBriefly on engineering. Thirty-eight tests, all passing. 1,330 indexed "
             "passages. One command reproduces the stack.\n\nSeven real defects, and I list them "
             "because of what they have in common: none would have been caught by reading the code. "
             "The SEC downloader had never worked — it fetched numeric XBRL data that the "
             "HTML-parsing ingestion could never consume. Two apps were missing from INSTALLED_APPS, "
             "so the ingestion command didn't exist at all.\n\nAnd the last one is the one I'd flag "
             "in any code review: the test suite would create a database wherever the environment "
             "pointed — including production. It actually did, once. That's pinned to a local "
             "instance now.\n\nThe lesson I'd take away is that running the thing end to end found "
             "everything the type checker and the unit tests missed.")

    # 13 — close ------------------------------------------------------------
    n += 1; s = blank(prs)
    rect(s, 0, 0, W, H, fill=NAVY)
    rect(s, Inches(0.9), Inches(2.3), Inches(1.1), Inches(0.06), fill=RGBColor(0x63, 0xB3, 0xED))
    text(s, Inches(0.9), Inches(1.55), Inches(11.5), Inches(0.7),
         [("Thank you", 44, False, WHITE, HEAD_FONT)])
    text(s, Inches(0.9), Inches(2.7), Inches(11.5), Inches(2.2),
         [("ThesisLedger turns an investment thesis into testable claims and checks each one "
           "against the filing record.", 19, False, RGBColor(0xBE, 0xD5, 0xEC)),
          ("", 10, False, WHITE),
          ("It is deliberately conservative: it will tell you it does not know before it will "
           "tell you something it cannot prove.", 19, True, WHITE)], spacing=1.35)
    text(s, Inches(0.9), Inches(5.6), Inches(11.5), Inches(0.9),
         [("github.com/henryng15/thesisledger", 15, False, RGBColor(0x9A, 0xB8, 0xD8), MONO_FONT),
          ("Questions welcome", 15, False, RGBColor(0x7C, 0x9C, 0xC0))], spacing=1.5)
    notes(s, "[9:50-10:00]\n\nTo close: ThesisLedger turns an investment thesis into testable "
             "claims and checks each one against the filing record.\n\nIt's deliberately "
             "conservative. It will tell you it doesn't know before it tells you something it can't "
             "prove — and given what the alternative looks like in this domain, I think that's the "
             "right trade.\n\nHappy to take questions.")

    prs.save(str(OUT))
    print(f"wrote {OUT.relative_to(ROOT)} ({n + 1} slides so far)")


if __name__ == "__main__":
    build()
