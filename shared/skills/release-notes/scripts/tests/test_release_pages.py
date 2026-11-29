"""What the team page draws from a note's words. Every note here is invented (SMART-RULE-0008)."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_pages as rp  # noqa: E402


def team(**note) -> str:
    """The team page for one release holding one announced note."""
    front = {"kind": "changed", "title": note.get("title", "Quotes"), "look_out_for": note.get("look_out_for", "")}
    release = {"label": "App", "version": "1.2.0", "environments": {"production": "2026-10-01"},
               "notes": [{"front": front, "body": note.get("body", "")}]}
    return rp.build_team({"id": "team", "title": "What's changed"}, "production", [release])


class Inline(unittest.TestCase):
    def test_bold_on_one_line_and_over_a_line_break(self):
        self.assertEqual(rp.prose("Now **faster** to load"), "Now <b>faster</b> to load")
        self.assertEqual(rp.prose("Check **every open\nquote** today"), "Check <b>every open\nquote</b> today")

    def test_backticks_become_code_and_bold_inside_code_is_left_alone(self):
        self.assertEqual(rp.prose("Type `quote-ref` in the box"), "Type <code>quote-ref</code> in the box")
        self.assertEqual(rp.prose("Use `a ** b ** c` as is"), "Use <code>a ** b ** c</code> as is")
        self.assertEqual(rp.prose("**Type `ref` first**"), "<b>Type <code>ref</code> first</b>")

    def test_unmatched_markers_stay_as_plain_text(self):
        self.assertEqual(rp.prose("Costs ** are shown"), "Costs ** are shown")
        self.assertEqual(rp.prose("A lone ` mark"), "A lone ` mark")
        self.assertEqual(rp.prose("2 ** 3 and 4 ** 5"), "2 ** 3 and 4 ** 5")
        # An unclosed ** never reaches into the next paragraph for a partner.
        self.assertEqual(rp.prose("Open **here\n\nand **closed** there"), "Open **here\n\nand <b>closed</b> there")
        # A backtick pair never spans lines.
        self.assertEqual(rp.prose("one ` two\nthree ` four"), "one ` two\nthree ` four")

    def test_note_text_can_never_become_markup(self):
        for text in ("<script>alert(1)</script>", "**<script>x</script>**", "`<img src=x onerror=y>`",
                     '<b onclick="x">hello</b>', "a \x000\x00 b `c`"):
            out = rp.prose(text)
            self.assertEqual(re.findall(r"<[^>]*>", out), re.findall(r"</?(?:b|code)>", out), out)
            self.assertNotIn("\x00", out)
        self.assertEqual(rp.prose("**<script>x</script>**"), "<b>&lt;script&gt;x&lt;/script&gt;</b>")

    def test_a_title_drops_matched_markers_and_keeps_the_words(self):
        self.assertEqual(rp.plain("**Quotes** now show `GST`"), "Quotes now show GST")
        self.assertEqual(rp.plain("Costs ** and <b>tags</b>"), "Costs ** and &lt;b&gt;tags&lt;/b&gt;")


class Tables(unittest.TestCase):
    BODY = "Prices changed:\n\n| Plan | Price |\n|---|---:|\n| **Basic** | `10` |\n| Plus | 20 | extra |\n| Solo |\n\nAsk if unsure."

    def test_a_pipe_table_becomes_a_table_in_a_scrolling_wrapper(self):
        out = rp.note_body(self.BODY)
        self.assertEqual(out, (
            "<p>Prices changed:</p>"
            '<div class="tbl" tabindex="0"><table><thead><tr><th>Plan</th><th>Price</th></tr></thead><tbody>'
            "<tr><td><b>Basic</b></td><td><code>10</code></td></tr>"
            "<tr><td>Plus</td><td>20</td></tr>"       # a longer row is cut to the header
            "<tr><td>Solo</td><td></td></tr>"         # a shorter one is padded
            "</tbody></table></div>"
            "<p>Ask if unsure.</p>"))
        self.assertRegex(rp.CSS, r"\.tbl \{[^}]*overflow-x:auto")

    def test_a_table_without_outer_pipes_and_an_escaped_pipe_in_a_cell(self):
        out = rp.note_body("Field | Meaning\n--- | ---\na \\| b | either")
        self.assertIn("<th>Field</th><th>Meaning</th>", out)
        self.assertIn("<td>a | b</td><td>either</td>", out)

    def test_a_line_that_merely_contains_a_pipe_is_text(self):
        for text in ("Choose yes | no on the form", "Choose yes | no\nthen save | close",
                     "Totals\n---\nmore", "One | two | three\n---|---\nrule of another width"):
            out = rp.note_body(text)
            self.assertNotIn("<table", out, text)
            self.assertEqual(out, "<p>" + rp.prose(text) + "</p>")

    def test_a_cell_cannot_inject_markup(self):
        out = rp.note_body("| Name |\n|---|\n| <script>x</script> |")
        self.assertIn("<td>&lt;script&gt;x&lt;/script&gt;</td>", out)
        self.assertNotIn("<script", out)

    def test_a_body_without_a_table_is_one_paragraph_as_before(self):
        self.assertEqual(rp.note_body("First line\nsecond line"), "<p>First line\nsecond line</p>")
        self.assertEqual(rp.note_body(""), "")


class TeamPage(unittest.TestCase):
    def test_body_look_out_for_and_title_all_read_the_markers(self):
        page = team(title="**Quotes** show `GST`", body="Totals are **now\nrounded**.",
                    look_out_for="Old quotes keep **their** total; see `Q-100`.")
        self.assertIn('<span class="tag">changed</span>Quotes show GST</h4>', page)
        self.assertIn("<p>Totals are <b>now\nrounded</b>.</p>", page)
        self.assertIn("<b>Look out for:</b> Old quotes keep <b>their</b> total; see <code>Q-100</code>.</div>", page)
        shown = page.split("</style>")[1].split("<script>")[0]
        self.assertNotIn("**", shown)
        self.assertNotIn("`", shown)

    def test_a_hostile_note_is_shown_as_text_in_every_field(self):
        bad = "<script>alert(1)</script> **open and a lone ` mark"
        page = team(title=bad, body=bad, look_out_for=bad)
        self.assertEqual(page.count("<script>"), 1)   # the page's own search script
        self.assertEqual(page.count("&lt;script&gt;alert(1)&lt;/script&gt; **open and a lone ` mark"), 3)

    def test_long_strings_wrap_and_the_styles_use_the_page_tokens(self):
        self.assertRegex(rp.CSS, r"\.it h4, \.it p, \.look \{ overflow-wrap:anywhere; \}")
        added = rp.CSS[rp.CSS.index(".it h4, .it p"):rp.CSS.index(".tag {")]
        self.assertIn("var(--sunk)", added)
        self.assertIn("var(--line)", added)
        self.assertNotRegex(added, r"#[0-9a-fA-F]{3,6}\b")   # no colour outside the light and dark tokens


class ReviewPoints(unittest.TestCase):
    def test_a_sentence_with_a_pipe_under_a_table_is_not_a_row(self):
        html = rp.note_body("| A | B |\n|---|---|\n| 1 | 2 |\nSee old | new and more | words here")
        self.assertEqual(html.count("<tr>"), 2)
        self.assertIn("See old", html.split("</table>")[1])

    def test_a_date_that_is_not_a_date_is_escaped(self):
        self.assertNotIn("<img", rp.day("2026-02-30<img src=x>"))


if __name__ == "__main__":
    unittest.main()
