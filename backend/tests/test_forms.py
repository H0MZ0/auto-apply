from app.applications.forms import authorized_key, form_requirements


def test_form_requires_manual_review_for_unknown_answers_or_legal_fields():
    fields, blockers = form_requirements(
        {
            "questions": [
                {
                    "required": True,
                    "label": "Name",
                    "fields": [{"name": "first_name", "type": "input_text"}],
                },
                {
                    "required": True,
                    "label": "Work authorization",
                    "fields": [{"name": "question_1", "type": "multi_value_single_select"}],
                },
            ],
            "data_compliance": [{"type": "gdpr"}],
        }
    )
    assert "resume" in fields
    assert "Work authorization" in blockers
    assert any("compliance" in blocker for blocker in blockers)


def test_partner_key_is_only_used_for_one_explicit_board(monkeypatch):
    monkeypatch.setenv("GREENHOUSE_BOARD_API_KEY", "fixture")
    monkeypatch.setenv("GREENHOUSE_AUTHORIZED_BOARD", "owner-authorized-board")
    assert authorized_key("other") is None
    assert authorized_key("owner-authorized-board") == "fixture"


def test_unrecognized_gpa_and_authentication_questions_require_review():
    for label in ("Required GPA", "CAPTCHA", "MFA"):
        _, reasons = form_requirements(
            {
                "questions": [
                    {
                        "label": label,
                        "required": True,
                        "fields": [{"name": "custom_question", "type": "input_text"}],
                    }
                ]
            }
        )
        assert label in reasons
