"""`MiaDocumentExtractor`'ın kendi reply-parsing disiplini.

`_parse_extraction_reply` saf bir fonksiyon (ağ yok), bu yüzden testlerin
çoğu doğrudan onu hedefliyor: fence temizleme, önsöz/sonsöz kırpma,
`balance_json_brackets` ile tek atışlık kurtarma, ve dokümante edilmiş
sarmal şekillerinin (candidates/results/items, tek nesne) açılması.
`extract_fields`'in kendisi, gerçek `openai.OpenAI` istemcisinin yerine
sahte bir nesne konarak uçtan uca bir kez ayrıca test ediliyor.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from peanottsmor.llm.circuit_breaker import CircuitBreaker
from peanottsmor.web.errors import WebError
from peanottsmor.web.ocr import MiaDocumentExtractor, _parse_extraction_reply, ocr_text_blocks


def _candidate(field_value: str = "1.234,56 TL") -> dict[str, object]:
    return {
        "fields": {"toplam tutar": field_value},
        "source_ref": "page[1]/text[3]",
        "source_text": "Toplam tutar: 1.234,56 TL",
    }


def test_a_bare_json_array_parses() -> None:
    raw = f'[{_candidate()!r}]'.replace("'", '"')
    assert _parse_extraction_reply(raw) == [_candidate()]


def test_a_fenced_array_is_unwrapped() -> None:
    import json

    fence = "```"
    raw = f"{fence}json\n{json.dumps([_candidate()])}\n{fence}"
    assert _parse_extraction_reply(raw) == [_candidate()]


def test_a_preamble_and_postamble_sentence_are_trimmed() -> None:
    import json

    raw = f"İşte sonuç:\n{json.dumps([_candidate()])}\nUmarım yardımcı olur."
    assert _parse_extraction_reply(raw) == [_candidate()]


def test_a_truncated_reply_with_one_extra_closer_is_repaired() -> None:
    import json

    # One closing bracket too many -- `balance_json_brackets`'s own measured
    # live failure shape, reused here for the extractor's reply.
    raw = json.dumps([_candidate()]) + "]"
    assert _parse_extraction_reply(raw) == [_candidate()]


def test_a_dict_root_wrapped_under_a_documented_key_is_unwrapped() -> None:
    import json

    for key in ("candidates", "results", "items"):
        raw = json.dumps({key: [_candidate()]})
        assert _parse_extraction_reply(raw) == [_candidate()], key


def test_a_single_candidate_object_not_wrapped_in_a_list_is_accepted() -> None:
    import json

    raw = json.dumps(_candidate())
    assert _parse_extraction_reply(raw) == [_candidate()]


def test_a_string_cut_mid_token_is_refused_not_guessed() -> None:
    # Missing content, not punctuation -- `balance_json_brackets` itself
    # refuses to guess the rest of an unterminated string, so this must
    # still fail after the one repair attempt.
    raw = '[{"fields": {"x": "abc'
    with pytest.raises(WebError) as excinfo:
        _parse_extraction_reply(raw)
    assert excinfo.value.error_code == "extraction_schema_mismatch"


def test_a_dict_root_with_no_recognised_wrapper_key_and_no_fields_key_is_refused() -> None:
    # A dict that is not itself a plausible single candidate and does not
    # name a known list wrapper -- nothing here should be guessed at.
    import json

    with pytest.raises(WebError):
        _parse_extraction_reply(json.dumps({"unrelated": "shape"}))


class _FakeCompletions:
    def __init__(self, content: str | None, *, raises: Exception | None = None) -> None:
        self._content = content
        self._raises = raises
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object):
        self.calls.append(kwargs)
        if self._raises is not None:
            raise self._raises
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))]
        )


class _FakeClient:
    def __init__(self, content: str | None, *, raises: Exception | None = None) -> None:
        self.chat = SimpleNamespace(completions=_FakeCompletions(content, raises=raises))


def _extractor(content: str | None = None, *, raises: Exception | None = None) -> tuple[MiaDocumentExtractor, _FakeClient]:
    extractor = MiaDocumentExtractor(api_key="fake", base_url="https://fake.test", model="fake-model")
    fake = _FakeClient(content, raises=raises)
    extractor.client = fake
    return extractor, fake


def test_extract_fields_end_to_end_with_a_fenced_reply() -> None:
    import json

    extractor, fake = _extractor(f"```json\n{json.dumps([_candidate()])}\n```")

    result = extractor.extract_fields(
        target="toplam tutar",
        passages=({"locator": "page[1]/text[3]", "text": "Toplam tutar: 1.234,56 TL", "page": 1},),
        locale="tr_TR",
    )

    assert result == (_candidate(),)
    sent = json.loads(fake.chat.completions.calls[0]["messages"][1]["content"])
    assert "example" in sent
    assert sent["target"] == "toplam tutar"


def test_extract_fields_reachability_failure_trips_the_breaker_not_a_bad_reply() -> None:
    breaker = CircuitBreaker(failure_threshold=1)
    ok_extractor, _ = _extractor("not json at all {{{")
    ok_extractor.circuit_breaker = breaker

    with pytest.raises(WebError):
        ok_extractor.extract_fields(target="x", passages=(), locale=None)
    # A reachable-but-unparsable reply is not a provider outage.
    breaker.before_call()

    failing_extractor, _ = _extractor(None, raises=RuntimeError("connection reset"))
    failing_extractor.circuit_breaker = breaker
    with pytest.raises(WebError):
        failing_extractor.extract_fields(target="x", passages=(), locale=None)
    from peanottsmor.llm.circuit_breaker import CircuitOpenError

    with pytest.raises(CircuitOpenError):
        breaker.before_call()


def test_ocr_text_blocks_splits_on_det_regions_and_skips_the_table_region() -> None:
    raw = (
        "ovi\n"
        "<|det|>title [38, 38, 645, 113]<|/det|>BANKACILIK SEKTÖRÜ TOPLAM KREDİ\n"
        "<|det|>text [37, 194, 481, 240]<|/det|>BDDK Aylık Bülten\n"
        "<|det|>table [36, 288, 967, 848]<|/det|><table><tr><td>Dönem</td></tr></table>\n"
        "<|det|>text [37, 897, 405, 938]<|/det|>Kaynak: BDDK"
    )

    blocks = ocr_text_blocks(raw)

    assert blocks == (
        "BANKACILIK SEKTÖRÜ TOPLAM KREDİ",
        "BDDK Aylık Bülten",
        "Kaynak: BDDK",
    )


def test_ocr_text_blocks_falls_back_to_lines_without_det_tags() -> None:
    raw = "Birinci satır\nİkinci satır\n\nÜçüncü satır"

    assert ocr_text_blocks(raw) == ("Birinci satır", "İkinci satır", "Üçüncü satır")


def test_ocr_text_blocks_of_empty_text_is_empty() -> None:
    assert ocr_text_blocks("") == ()
