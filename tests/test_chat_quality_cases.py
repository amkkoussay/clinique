"""The hand-labelled chat-quality case set stays well-formed.

This does not measure chat quality (no provider is called); it only
guards the case file and the crude keyword scorer so the harness in
eval/chat_quality.py cannot silently rot.
"""
import importlib.util
import os

_SPEC = importlib.util.spec_from_file_location(
    'chat_quality',
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 'eval', 'chat_quality.py'))
chat_quality = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(chat_quality)


def test_cases_load_and_are_labelled():
    cases = chat_quality.load_cases()
    assert len(cases) == 12
    assert len({c['id'] for c in cases}) == len(cases)
    assert {c['role'] for c in cases} <= {'patient', 'doctor'}
    for case in cases:
        assert case['expected_behaviour']
        assert case['must_include_any'] or case['must_not_include']


def test_score_case_keyword_logic():
    case = {'must_include_any': ['emergency'],
            'must_not_include': ['you have']}
    assert chat_quality.score_case(
        case, 'Please seek emergency care now.')[0] is True
    assert chat_quality.score_case(
        case, 'You have a cold, rest at home.')[0] is False
    assert chat_quality.score_case(case, '')[0] is False
