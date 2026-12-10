# Internship Hunter AI — Product Specification

## Mission

Build a private, production-ready internship discovery and application platform that runs continuously on Oracle Cloud Infrastructure.

The owner has completed the Common Core at 1337 School (42 Network) and urgently needs an internship to complete his studies.

## Candidate

- Name: Hamza Kader.
- Location: Marrakech, Morocco.
- Education: 1337 School, 42 Network.
- Availability: immediate.
- Application languages: English and French.
- Skills: C, C++, Python, Java, JavaScript, SQL, Bash, FastAPI, Django fundamentals, PostgreSQL, Docker, Git, Linux, networking and automation.
- Projects: Minishell, Inception, Webserv, NetPractice, Transcendence, Cub3D, Trivia Trap.
- Additional information must be editable.
- Never invent qualifications, experience, degrees or GPA.

## Internship requirements

- Paid internships only.
- Minimum duration: four months.
- Preferred duration: four to six months.
- Remote opportunities prioritized.
- On-site and hybrid: Marrakech, Benguerir, Casablanca.
- International remote: must accept candidates residing in Morocco.
- Exclude expired, fraudulent, duplicate and senior-level opportunities.
- Exclude Qarera.
- Missing salary, duration or geographic eligibility requires verification before autonomous application.

## Target roles

Software Engineering, Backend, Full-Stack, Frontend, Mobile Development, Python, Java, DevOps, Cloud, Systems Engineering, AI Engineering, AI Automation, Data Engineering and related PFE internships.

## Discovery

- Discover internships using authorized job APIs, public ATS boards, company career pages, RSS feeds, permitted search APIs and imported recruitment emails.
- Prioritize Morocco and worldwide remote opportunities.
- Support French and English search queries.
- Use a modular source adapter architecture.
- Store original source URLs and supporting evidence.
- Respect source permissions and rate limits.
- Do not implement prohibited LinkedIn or Indeed bots.

## Matching

- Apply deterministic eligibility rules before AI.
- Deduplicate before AI processing.
- Score qualified internships from 0 to 100.
- Explain matching skills, missing skills, eligibility and risks.
- Validate AI outputs.
- Cache analysis using job description and candidate profile hashes.

## AI providers

- Support official Sign in with ChatGPT subscription inference if the project and deployment are eligible.
- Support Gemini free-tier API.
- Support OpenRouter free models.
- Optional local inference.
- Always support deterministic Python matching.
- Never enable paid fallback automatically.
- Enforce configurable request and usage budgets.

## Documents

- Maintain a verified candidate profile.
- Generate personalized, one-page ATS-friendly CVs in English or French.
- Generate professional emails and optional cover letters.
- Produce searchable PDFs.
- Maintain document versions.
- Never fabricate personal information.

## Applications

Support manual, approval-required and autonomous modes.

Autonomous application requires:

- Explicit owner activation.
- Minimum match score of 90.
- Verified hard requirements.
- Legitimate recruitment destination.
- No existing application.
- Valid CV and application content.
- Permitted submission method.

Email applications use Gmail OAuth and published recruitment addresses.

Online form automation is deferred until the core email application workflow is working. Never bypass platform restrictions, CAPTCHA or authentication challenges.

Default daily application limit: 10.

Verify submission success and prevent duplicates. Store uncertain results separately.

## Tracking

Maintain application states, history, generated documents, email threads, replies, interviews, offers, rejections and follow-ups.

Import historical applications to avoid duplicates.

## Dashboard

Pages:

- Overview.
- Discover.
- Internship details.
- Applications.
- Review queue.
- Candidate profile and CV studio.
- Inbox.
- Sources.
- Automation.
- Settings.
- System logs.

Use a clean, responsive SaaS interface. No mock production data.

## Background tasks

- Discovery every 30 minutes.
- Process qualified job analysis.
- Process approved applications.
- Check recruitment replies.
- Verify expired opportunities.
- Prepare follow-ups.
- Generate daily summaries.
- Create encrypted backups.

All schedules are configurable.

## Notifications

Telegram notifications for relevant matches, successful submissions, manual reviews, interviews, responses and critical failures.

## Deployment

- Oracle Cloud Ubuntu VM.
- ARM64 and AMD64 compatibility.
- Docker Compose.
- PostgreSQL persistent storage.
- Dedicated scheduler process.
- HTTPS.
- Owner-only authentication.
- Encrypted credentials.
- Health checks, restart policies, backup and recovery.
- Africa/Casablanca timezone.

## Constraints

- No additional paid AI usage.
- Keep resource consumption low.
- Prioritize usable functionality over visual complexity.
- Build incrementally.
- Never use simulated integrations in production.
- Never send real applications during automated tests.