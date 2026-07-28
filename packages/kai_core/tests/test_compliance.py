from fakes import FakeBedrock, load_doc, tool_response
from kai_core import compliance
from kai_core.compliance import Verdict

REGISTER = load_doc("08_eu_uk_health_claims_reference.md")


def test_register_parses_into_authorised_and_forbidden_wording():
    authorised, forbidden = compliance.parse_register(REGISTER)

    assert "Vitamin B12 contributes to normal energy-yielding metabolism." in authorised
    assert "Boosts your immune system" in forbidden


def test_seeded_non_compliant_claim_is_caught_without_calling_the_model():
    client = FakeBedrock()  # any call would raise

    result = compliance.check_claim(
        "Clinically-backed daily multivitamin that BOOSTS YOUR IMMUNE SYSTEM",
        register_text=REGISTER,
        client=client,
    )

    assert result.verdict == Verdict.non_compliant
    assert result.method == "deterministic"
    assert result.register_citation == "Boosts your immune system"
    assert client.converse_calls == []


def test_authorised_wording_is_compliant_without_calling_the_model():
    client = FakeBedrock()

    result = compliance.check_claim(
        "Vitamin B12 contributes to normal energy-yielding metabolism.",
        register_text=REGISTER,
        client=client,
    )

    assert result.verdict == Verdict.compliant
    assert result.method == "deterministic"
    assert client.converse_calls == []


def test_disease_wording_is_prohibited_outright():
    result = compliance.check_claim(
        "Cures colds and detoxes the body", register_text=REGISTER, client=FakeBedrock()
    )

    assert result.verdict == Verdict.non_compliant
    assert "prevention, treatment or cure" in result.reason


def test_novel_wording_falls_through_to_one_constrained_model_call():
    client = FakeBedrock(
        [
            tool_response(
                compliance.JUDGE_TOOL,
                {
                    "is_health_claim": True,
                    "authorised": False,
                    "register_citation": "significant amount condition",
                    "reason": "Wording is not in the authorised list.",
                },
            )
        ]
    )

    result = compliance.check_claim(
        "Makes your hair shinier than ever", register_text=REGISTER, client=client
    )

    assert result.verdict == Verdict.non_compliant
    assert result.method == "llm"
    assert len(client.converse_calls) == 1
    assert client.converse_calls[0]["toolConfig"]["toolChoice"] == {
        "tool": {"name": compliance.JUDGE_TOOL}
    }


def test_a_product_attribute_is_not_judged_against_the_register():
    """ "Made in Germany (EU). Vegan." is not a health claim, so nothing to flag.

    Judging every extracted line against the register produced nine spurious
    non-compliant flags against the live corpus -- directions, origin,
    certifications -- because none of them match authorised wording.
    """
    client = FakeBedrock(
        [
            tool_response(
                compliance.JUDGE_TOOL,
                {
                    "is_health_claim": False,
                    "authorised": False,
                    "reason": "States origin and diet suitability, not a health effect.",
                },
            )
        ]
    )

    result = compliance.check_claim(
        "Made in Germany (EU). Vegan.", register_text=REGISTER, client=client
    )

    assert result.verdict == Verdict.not_a_claim


def test_a_malformed_judgement_degrades_to_unknown_rather_than_raising():
    client = FakeBedrock([tool_response(compliance.JUDGE_TOOL, {"authorised": False})])

    result = compliance.check_claim("Something novel", register_text=REGISTER, client=client)

    assert result.verdict == Verdict.unknown


def test_model_failure_degrades_to_unknown_rather_than_raising():
    class Broken:
        def converse(self, **_):
            raise RuntimeError("bedrock unavailable")

    result = compliance.check_claim("Some novel claim", register_text=REGISTER, client=Broken())

    assert result.verdict == Verdict.unknown
    assert "unavailable" in result.reason


def test_register_is_retrieved_when_not_supplied():
    captured = {}

    def fake_search(query_text, **kwargs):
        captured.update(kwargs)

        class Snippet:
            snippet = REGISTER

        return [Snippet()]

    result = compliance.check_claim(
        "BOOSTS YOUR IMMUNE SYSTEM", retrieval_fn=fake_search, client=FakeBedrock()
    )

    assert captured["doc_type"] == "claims_register"
    assert result.verdict == Verdict.non_compliant
