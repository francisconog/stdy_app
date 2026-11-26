"""Colors, highlights and underlines in Anki fields become the few inline tags the app renders (frontend
src/lib/markdown.ts, rehypeInlineStyles), mapped to a fixed palette."""
import pytest

from content.api import _excerpt
from ingest.sources.anki_cards.apkg import highlight, html_to_markdown, plain_text, text_color


@pytest.mark.parametrize("value, name", [
    ("rgb(255, 0, 0)", "red"), ("#ff3b30", "red"), ("red", "red"), ("#34c759", "green"), ("rgb(0, 0, 255)", "blue"),
    ("rgb(0, 0, 0)", None), ("rgb(52, 58, 64)", None), ("#ffffff", None), ("var(--field-fg)", None),
    ("yellow", "orange"),  # yellow text would be unreadable
])
def test_text_colors(value, name):
    assert text_color(value) == name


@pytest.mark.parametrize("value, name", [
    ("rgb(255, 255, 0)", "yellow"), ("rgb(207, 244, 245)", "cyan"), ("rgb(178, 245, 180)", "green"),
    ("rgb(220, 233, 255)", "blue"), ("rgb(255, 190, 190)", "red"), ("rgb(236, 191, 235)", "purple"),
    ("rgb(222, 222, 222)", "gray"), ("rgb(255, 255, 255)", None), ("var(--field-bg)", None),
    ("rgba(255, 255, 0, 0)", None),
])
def test_highlights(value, name):
    assert highlight(value) == name


@pytest.mark.parametrize("html, markdown", [
    ('<span style="color: rgb(255, 0, 0);">vermelho</span> e <span style="background-color: yellow">amarelo</span>',
     '<span class="c-red">vermelho</span> e <mark class="hl-yellow">amarelo</mark>'),
    ('<font color="#ff3b30">fonte</font> <u>sublinhado</u> <span style="text-decoration: underline">também</span>',
     '<span class="c-red">fonte</span> <u>sublinhado</u> <u>também</u>'),
    # both on one tag: the highlight outside
    ('<span style="color: red; background-color: rgb(255, 255, 0)">ambos</span>',
     '<mark class="hl-yellow"><span class="c-red">ambos</span></mark>'),
    # colors outside emphasis, so ** touches the words (also a word bolded from its second letter)
    ('<b><span style="color:red">termo</span></b>s e s<b><span style="color:red">ervindo</span></b>',
     '<span class="c-red">**termo**</span>s e s<span class="c-red">**ervindo**</span>'),
    # spaces inside a colored bold move out
    ('a<b><span style="color:red"> termo </span></b>b', 'a <span class="c-red">**termo**</span> b'),
    # across lines: closed at the end of each paragraph, reopened on the next
    ('<div style="background-color: rgb(207, 244, 245)">linha 1<br>linha <b>2</b></div>',
     '<mark class="hl-cyan">linha 1</mark>\n\n<mark class="hl-cyan">linha **2**</mark>'),
    # no color: black text, white or theme backgrounds; empty styles go; neighbours of one color join
    ('<span style="color: rgb(0,0,0); background-color: var(--field-bg)">nada</span>', "nada"),
    ('<b><u> </u></b>x', "x"),
    ('<span style="color:red">a</span><span style="color:red"> b</span>', '<span class="c-red">a b</span>'),
    # literal tags in the text stay escaped text
    ("texto &lt;u&gt; literal", r"texto \<u> literal"),
])
def test_html_to_markdown(html, markdown):
    assert html_to_markdown(html) == markdown


def test_colors_in_table_cells():
    md = html_to_markdown('<table><tr><td><span style="color:red">a</span></td><td>b</td></tr></table>')
    assert '| <span class="c-red">a</span> | b |' in md


def test_plain_text_and_excerpts_drop_them():
    assert plain_text('<span style="color:red">Penal</span> <u>Geral</u>') == "Penal Geral"
    assert _excerpt('<mark class="hl-yellow">O **termo**</mark> e <span class="c-red">x</span> \\<u>') == \
        "O **termo** e x \\<u>"


@pytest.mark.parametrize("text, rest", [
    ('<span class="c-red">**ERRADO.**</span>\n\nPara o', "Para o"),
    ('<mark class="hl-red"><span class="c-red">**CERTO**</span></mark>. Texto', "Texto"),
    ('<span class="c-red">**ERRADO**</span>**.**\n\nY', "Y"),
    ('<span class="c-red">**ERRADO. Contradição**</span> aqui', '<span class="c-red">**Contradição**</span> aqui'),
    ("*ERRADO* - texto", "texto"),
])
def test_a_colored_verdict_is_read_and_removed(text, rest):
    from ingest.sources.anki_cards import split_verdict
    assert split_verdict(text) == ("CERTO" if "CERTO" in text else "ERRADO", rest)
