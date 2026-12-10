from app.inbox import alert_listings, classify


def test_reply_classification_stays_conservative():
    assert classify("Interview invitation", "Let's schedule your interview.") == "interview"
    assert classify("Re: application", "We are unable to offer you an interview.") == "rejection"
    assert classify("Candidature", "Merci pour votre candidature.") == "reply"
    assert classify("Invitation à un entretien", "Bonjour") == "interview"


def test_alert_import_uses_known_ats_hosts_without_following_redirects():
    message = b"""Subject: Job alert
From: alerts@example.org
Content-Type: text/html

<p><a href="https://example.org/redirect">Redirect</a>
<a href="https://job-boards.greenhouse.io/example/jobs/123">Backend Intern</a></p>
"""
    (item,) = alert_listings(message)
    assert item.company == "example"
    assert item.url.host == "job-boards.greenhouse.io"
    assert "Subject: Backend Intern" in item.original


def test_digest_keeps_jobs_separate_and_retains_an_unsupported_link_for_review():
    unsupported = []
    raw = b"""Subject: New internships
Content-Type: text/html

<p>Other position pays 4,000 MAD.</p>
<a href="https://jobs.ashbyhq.com/acme/one">Backend internship</a>
<a href="https://jobs.lever.co/other/two">QA internship</a>
<a href="https://example.org/announcement">More opportunities</a>
"""
    jobs = alert_listings(raw, unsupported)
    assert len(jobs) == 2 and unsupported
    assert all("4,000" not in j.original for j in jobs)
