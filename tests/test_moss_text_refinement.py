from FiL_Design_ImageMind.common import moss_text_refinement as ocr


def _line(text, box):
    return ocr.TextLine(ocr._text_key(text), box)


def test_multiline_title_uses_only_matching_rows_and_keeps_original_text():
    lines = [
        _line("AFTER", (20, 40, 37, 108)), _line("HOURS", (44, 36, 64, 115)),
        _line("DOORS 21:30", (168, 43, 177, 91)),
    ]
    title = {"label": "text", "text": "AFTER\nHOURS", "bbox": [-89, -43, -21, 43]}
    caption = {"label": "text", "text": "DOORS 21:30", "bbox": [60, -38, 92, 26]}
    assert ocr._refine_text_items([title, caption], lines, 200, 160, 160, 200) == 2
    assert title == {"label": "text", "text": "AFTER\nHOURS", "bbox": [-80, -44, -36, 35]}
    assert caption["bbox"] == [68, -37, 77, 11]


def test_duplicate_text_requires_an_unambiguous_position():
    lines = [_line("OPEN", (20, 20, 35, 55)), _line("OPEN", (20, 93, 35, 128))]
    assert ocr._find_match("OPEN", (19, 21, 36, 54), lines, 100, 160) == (lines[0].box, ())
    assert ocr._find_match("OPEN", (20, 62, 35, 86), lines, 100, 160) is None
    assert ocr._find_match("CLOSED", (19, 21, 36, 54), lines, 100, 160) is None


def test_words_on_distant_rows_are_not_one_text_block():
    lines = [_line("NIGHT", (20, 40, 35, 108)), _line("SHIFT", (120, 38, 135, 110))]
    assert ocr._matches("NIGHT SHIFT", lines) == {}


def test_stacked_dates_and_cyrillic_footer_match_separate_blocks():
    lines = [
        _line("24.08 –", (69, 82, 85, 147)),
        _line("+", (76, 55, 79, 60)),
        _line("25.08", (82, 82, 96, 130)),
        _line("ОНЛАЙН· БЕСПЛАТНО • В ТГ", (98, 83, 100, 131)),
    ]
    dates = {"label": "text", "text": "24.08 — 25.08", "bbox": [10, 5, 31, 60]}
    footer = {"label": "text", "text": "ОНЛАЙН • БЕСПЛАТНО • В ТГ", "bbox": [33, 0, 43, 60]}
    assert ocr._refine_text_items([dates, footer], lines, 100, 160, 160, 100) == 2
    assert dates["text"] == "24.08 —\n25.08"
    assert dates["bbox"] == [19, 2, 46, 67]
    assert footer["text"] == "ОНЛАЙН • БЕСПЛАТНО • В ТГ"
    assert footer["bbox"] == [48, 3, 50, 51]


def test_user_quoted_text_keeps_its_original_whitespace():
    lines = [_line("AFTER", (20, 40, 37, 108)), _line("HOURS", (44, 36, 64, 115))]
    title = {"label": "text", "text": "AFTER HOURS", "bbox": [-89, -43, -21, 43]}
    assert ocr._refine_text_items([title], lines, 200, 160, 160, 200, ("AFTER HOURS",)) == 1
    assert title["text"] == "AFTER HOURS"
    assert title["bbox"] == [-80, -44, -36, 35]


def test_missing_ocr_keeps_the_validated_layout():
    source = '{"items":[{"label":"text","text":"TITLE","bbox":[0,0,20,40]}]}'
    assert ocr.refine_moss_reference_text(source, None, 0, 160, 200, False) == (
        source, {"status": "ocr_unavailable", "refined": 0, "kept_original": 1},
    )
