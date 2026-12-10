from io import BytesIO

import pytest
from pypdf import PdfReader

from app.documents import generate_cv
from app.profile import Fact, Profile


@pytest.mark.parametrize(
    ("language", "heading"), [("en", "Technical skills"), ("fr", "Compétences techniques")]
)
def test_searchable_cv_renders_one_page_and_only_verified_facts(language, heading):
    profile = Profile(
        facts=[
            Fact(kind="name", value="Alex Example", verified=True),
            Fact(kind="skill", value="Python", verified=True),
            Fact(kind="experience", value="Unverified position"),
        ]
    )
    reader = PdfReader(BytesIO(generate_cv(profile, language)))
    assert len(reader.pages) == 1
    content = reader.pages[0].extract_text()
    assert heading in content
    assert "Alex Example" in content
    assert "Python" in content
    assert "Unverified position" not in content


def test_cv_requires_verified_name():
    with pytest.raises(ValueError, match="verified candidate name"):
        generate_cv(Profile(facts=[Fact(kind="name", value="Alex Example")]), "en")
