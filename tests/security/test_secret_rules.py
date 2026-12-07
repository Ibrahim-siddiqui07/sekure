import pytest

from sekure.security import secret_rules

from .corpus_secrets import NEGATIVE, POSITIVE

CASES = [(rule, text) for rule, texts in POSITIVE.items() for text in texts]


@pytest.mark.parametrize("rule,text", CASES)
def test_positive(rule, text):
    assert rule in {f.rule_id for f in secret_rules.scan(text)}


@pytest.mark.parametrize("text", NEGATIVE)
def test_negative(text):
    assert secret_rules.scan(text) == []


def test_only_first_512kb_scanned():
    key = "AKIA" + "Q" * 16
    pad = "a" * secret_rules.MAX_SCAN_BYTES
    assert secret_rules.scan(pad + "\n" + key) == []
    assert secret_rules.scan(key + "\n" + pad)


def test_finding_never_echoes_the_secret():
    key = "AKIA" + "Q" * 16
    finding = secret_rules.scan(key)[0]
    assert key not in finding.reason and key not in finding.hint
