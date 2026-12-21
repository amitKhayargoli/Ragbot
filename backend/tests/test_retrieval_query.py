from ragbot.retrieval import (
    _embedding_query,
    is_features_question,
    is_general_contact_question,
    is_general_service_question,
    is_generic_pricing_question,
    is_pricing_question,
)


def test_specific_service_questions_keep_their_search_terms() -> None:
    assert _embedding_query("what ott services do you offer") == "what ott services do you offer"
    question = "what OTT platforms or IPTV services do you offer?"
    assert _embedding_query(question) == question


def test_general_service_question_keeps_the_overview_search() -> None:
    assert is_general_service_question("what services do you provide?")
    assert _embedding_query("what services do you provide?") == (
        "What services does this company offer?"
    )
    assert not is_general_service_question("what OTT services do you offer?")


def test_contact_request_uses_contact_search() -> None:
    assert is_general_contact_question("give me your contact")
    assert _embedding_query("give me your contact") == (
        "Company contact information email phone number office address"
    )


def test_features_question_is_detected_separately_from_pricing() -> None:
    assert is_features_question("tell me about the features")
    assert is_features_question("what hardware and capabilities does the STB have?")
    assert not is_features_question("tell me about your pricing plans")
    assert is_pricing_question("tell me about your pricing plans")
    assert _embedding_query("tell me about your pricing plans").startswith("What plans")


def test_pricing_rewrite_only_applies_to_generic_pricing_questions() -> None:
    assert is_generic_pricing_question("tell me about your pricing plans")
    assert is_generic_pricing_question("how much does it cost?")
    assert not is_generic_pricing_question(
        "How much does the Zephyr plan cost and how many seats are included?"
    )
    assert not is_generic_pricing_question("What is the STB price?")


def test_specific_pricing_question_keeps_the_subject_entity() -> None:
    question = "How much does the Zephyr plan cost and how many seats are included?"
    assert is_pricing_question(question)
    assert _embedding_query(question) == question

    short_question = "Zephyr plan cost"
    assert is_pricing_question(short_question)
    assert _embedding_query(short_question) == short_question
