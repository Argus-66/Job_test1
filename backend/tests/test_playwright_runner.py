from backend.automation.playwright_runner import _looks_like_question_clue, _match_option_label


def test_looks_like_question_clue_detects_application_prompts():
    assert _looks_like_question_clue('Do you need sponsorship?')
    assert _looks_like_question_clue('expected compensation')
    assert not _looks_like_question_clue('email address')


def test_match_option_label_prefers_close_option_text():
    options = ['Yes, I am', 'No, I am not']

    assert _match_option_label('yes', options) == 'Yes, I am'
    assert _match_option_label('No', options) == 'No, I am not'
    assert _match_option_label('I can relocate', ['Remote only', 'Open to relocate']) == 'Open to relocate'