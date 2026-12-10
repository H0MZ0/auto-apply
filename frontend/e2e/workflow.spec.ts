import { expect, test } from '@playwright/test'

const origin = process.env.E2E_ORIGIN ?? 'http://localhost:8098'

test('owner workflow persists evidence, documents and one safe application', async ({ page, request }) => {
  const base = '/api'
  const auth = await request.get(`${base}/profile`)
  expect(auth.status()).toBe(401)
  expect((await request.post(`${base}/auth/login`, { headers: { Origin: 'https://unrelated.example' } })).status()).toBe(403)

  await page.goto('/')
  await page.getByLabel('Owner password').fill(process.env.E2E_OWNER_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  expect((await page.request.get(`${base}/profile`)).ok()).toBeTruthy()
  const headers = { Origin: origin }
  const call = async (path: string, method: 'POST' | 'PUT', data?: unknown) => {
    const response = await page.request.fetch(`${base}${path}`, { method, headers, data })
    expect(response.ok(), `${path} ${response.status()} ${await response.text()}`).toBeTruthy()
    return response.json()
  }

  await call('/profile', 'PUT', { facts: [
    { kind: 'name', value: 'Alex Example', verified: true },
    { kind: 'skill', value: 'Python', verified: true },
  ] })
  const job = {
    original: 'Subject: Python backend internship\nMessage-ID: <e2e@example.org>\n\nPython API work.',
    company: 'Example', url: 'https://example.org/internship?utm_source=e2e',
  }
  const { posting_id: id } = await call('/recruitment-import', 'POST', job)
  expect((await call('/recruitment-import', 'POST', job)).posting_id).toBe(id)

  const listing = await (await page.request.get(`${base}/internships/${id}`)).json()
  expect(listing.match.status).toBe('review')
  const shell = await page.locator('aside').elementHandle()
  await page.getByRole('link', { name: 'Review queue' }).click()
  await page.getByRole('link', { name: 'Python backend internship' }).click()
  await expect(page.getByRole('heading', { name: 'Verify eligibility' })).toBeVisible()
  await expect(page.getByText('Needs verification', { exact: true })).toBeVisible()
  expect(await shell!.evaluate(node => node.isConnected)).toBe(true)
  await expect(page.getByRole('navigation', { name: 'Breadcrumb' })).toContainText('Internship details')
  const verified = await call(`/internships/${id}/verification`, 'PUT', {
    source_revision: listing.source_revision, evidence_url: 'https://example.org/internship', evidence: 'Synthetic evidence for the integration test.',
    paid: true, duration_months: 5, workplace: 'remote', eligible_countries: ['MA'],
  })
  expect(verified.match.status).toBe('eligible')
  expect(verified.match.score).toBe(40)

  const cv = await call('/documents/cv', 'POST', { posting_id: id, language: 'fr' })
  const email = await call('/documents/draft', 'POST', { posting_id: id, language: 'fr' })
  const pdf = await page.request.get(`${base}/documents/${cv.id}/content`)
  expect(pdf.headers()['content-type']).toContain('application/pdf')
  expect((await pdf.body()).subarray(0, 5).toString()).toBe('%PDF-')

  const app = await call('/applications', 'POST', { posting_id: id })
  const repeated = await page.request.post(`${base}/applications`, { headers, data: { posting_id: id } })
  expect(repeated.status()).toBe(409)
  await call(`/applications/${app.id}/prepare`, 'PUT', {
    cv_id: cv.id, email_id: email.id, recipient: 'careers@example.org',
    evidence_url: 'https://example.org/internship', published_recipient_confirmed: true,
  })
  await call(`/applications/${app.id}/approve`, 'POST')
  const preview = await call(`/applications/${app.id}/dry-run`, 'POST')
  expect(preview.attachment).toBe('CV-fr.pdf')
  expect(preview.dry_run).toBe(true)
  expect((await page.request.post(`${base}/applications/${app.id}/send`, { headers })).status()).toBe(403)
  await page.goto(`/applications?id=${app.id}`)
  await expect(page.getByRole('heading', { name: 'Application history' })).toBeVisible()
  await expect(page.getByText('Validated and built the email with its attachment in dry run')).toBeVisible()
  await page.getByRole('link', { name: 'Open CV Studio' }).click()
  await page.getByRole('button', { name: /CV · FR/ }).click()
  await expect(page.getByTitle('Generated CV preview')).toBeVisible()
  const paused = await call('/applications/automation/pause', 'PUT', { paused: true })
  expect(paused.paused).toBe(true)
  await page.goto('/automation')
  await expect(page.getByRole('button', { name: 'Resume delivery' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Free inference providers' })).toBeVisible()
  await page.goto('/logs')
  await expect(page.getByText('Owner paused applications')).toBeVisible()
  await page.goto('/')
  await expect(page.getByText('Python backend internship').first()).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible()
  const themeButton = page.getByRole('button', { name: 'Switch to dark mode' })
  if (await themeButton.isVisible()) await themeButton.click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByLabel('Owner password')).toBeVisible()
  expect((await page.request.get(`${base}/documents/${cv.id}/content`)).status()).toBe(401)
})
