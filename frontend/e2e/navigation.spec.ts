import { expect, test, type Page } from '@playwright/test'

const pages = [
  ['/', 'Overview'], ['/discover', 'Discover'], ['/review', 'Review queue'],
  ['/applications', 'Applications'], ['/inbox', 'Inbox'], ['/studio', 'CV Studio'],
  ['/profile', 'Candidate profile'], ['/sources', 'Sources'], ['/automation', 'Automation'],
  ['/settings', 'Settings'], ['/logs', 'System logs'],
]

async function signIn(page: Page) {
  await page.getByLabel('Owner password').fill(process.env.E2E_OWNER_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
}

async function checkPage(page: Page, title: string) {
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
  await expect(page.getByRole('navigation', { name: 'Workspace' }).locator('[aria-current=page]')).toHaveText(title)
  await expect(page.getByRole('navigation', { name: 'Breadcrumb' }).locator('[aria-current=page]')).toHaveText(title)
}

test('desktop sidebar stays in place while scrolling page content', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.route('**/api/auth/session', route => route.fulfill({ json: { authenticated: true } }))
  await page.route('**/api/profile', route => route.fulfill({ status: 503, json: { detail: 'Fixture endpoint' } }))
  await page.goto('/profile')
  await checkPage(page, 'Candidate profile')
  await page.locator('main').evaluate(main => { main.style.minHeight = '200vh' })

  const sidebar = page.getByRole('complementary').filter({ has: page.getByRole('navigation', { name: 'Workspace' }) })
  const before = await sidebar.boundingBox()
  await page.evaluate(() => window.scrollTo(0, 500))
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(400)
  await expect.poll(async () => (await sidebar.boundingBox())?.y).toBe(before?.y)
  await expect(sidebar.getByRole('link', { name: 'Overview' })).toBeInViewport()
})

test('all sidebar pages keep one document, shell and owner session', async ({ page }) => {
  let documents = 0
  let sessions = 0
  let filteredRequests = 0
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('request', req => {
    if (req.resourceType() === 'document' && req.frame() === page.mainFrame()) documents++
    const url = new URL(req.url())
    if (url.pathname === '/api/auth/session') sessions++
    if (url.pathname === '/api/internships' && url.searchParams.get('q') === 'Python') filteredRequests++
  })
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/')
  await signIn(page)
  await page.getByRole('button', { name: 'Switch to dark mode' }).click()
  // Sample the actual rendered shell each frame, including while API requests are pending.
  const monitor = await page.evaluateHandle(() => {
    const sidebar = document.querySelector('aside')!
    const header = document.querySelector('header')!
    const state = { broken: false, frames: 0 }
    function sample() {
      state.frames++
      state.broken ||= !sidebar.isConnected || !header.isConnected ||
        !sidebar.getClientRects().length || !header.getClientRects().length ||
        getComputedStyle(document.body).backgroundColor !== 'rgb(19, 21, 30)'
      requestAnimationFrame(sample)
    }
    sample()
    return state
  })
  let release!: () => void
  const delay = new Promise<void>(resolve => { release = resolve })
  await page.route('**/api/internships?*', async route => {
    await delay
    await route.continue()
  })
  const nav = page.getByRole('navigation', { name: 'Workspace' })
  for (const [path, title] of [...pages.slice(1), pages[0]]) {
    await nav.getByRole('link', { name: title, exact: true }).click()
    await checkPage(page, title)
    expect(new URL(page.url()).pathname).toBe(path)
    if (title === 'Discover') {
      await expect(page.getByRole('status', { name: 'Loading internships…' })).toBeVisible()
      release()
      await page.getByLabel('Search internships').fill('Python')
      await page.getByRole('button', { name: 'Search', exact: true }).click()
      await expect(page).toHaveURL(/q=Python/)
      await expect(page.getByRole('status', { name: 'Loading internships…' })).toHaveCount(0)
    }
  }
  await page.goBack()
  await checkPage(page, 'System logs')
  await page.goForward()
  await checkPage(page, 'Overview')
  await nav.getByRole('link', { name: 'Discover', exact: true }).click()
  await expect(page.getByLabel('Search internships')).toHaveValue('Python')
  expect(filteredRequests).toBe(1)
  expect(documents).toBe(1)
  expect(sessions).toBe(1)
  expect(await monitor.evaluate(state => !state.broken && state.frames > 1)).toBe(true)

  // Delay the production React bundle and inspect the canvas before React can render.
  let startReact!: () => void
  const bundle = new Promise<void>(resolve => { startReact = resolve })
  await page.route('**/assets/*.js', async route => { await bundle; await route.continue() })
  await page.reload({ waitUntil: 'commit' })
  await expect(page.locator('html')).toHaveCSS('background-color', 'rgb(19, 21, 30)')
  expect(await page.locator('#root').innerHTML()).toBe('')
  startReact()
  await checkPage(page, 'Discover')
  await expect(page.getByLabel('Search internships')).toHaveValue('Python')
  await page.getByRole('button', { name: 'Switch to light mode' }).click()
  for (const [path, title] of pages) {
    await page.goto(path)
    await checkPage(page, title)
    await expect(page.locator('html')).toHaveCSS('background-color', 'rgb(247, 248, 251)')
  }
  expect(errors).toEqual([])
})

test('empty registry identifies the action needed to start discovery', async ({ page }) => {
  await page.goto('/sources')
  await signIn(page)
  await expect(page.getByText('Discovery has no enabled company boards.', {exact:false})).toBeVisible()
  await expect(page.getByRole('button',{name:'Review board'}).first()).toBeVisible()
})

test('a protected 401 returns to sign-in and reopens the requested page', async ({ page, context }) => {
  await page.goto('/profile')
  await signIn(page)
  await expect(page.getByRole('heading', { name: 'Candidate facts' })).toBeVisible()
  await context.clearCookies()
  await page.getByRole('link', { name: 'System logs' }).click()
  await expect(page.getByLabel('Owner password')).toBeVisible()
  await expect(page.locator('aside')).toHaveCount(0)
  await signIn(page)
  await checkPage(page, 'System logs')
  await expect(page.getByRole('heading', { name: 'Operational events' })).toBeVisible()
})

test('leaving a loading page aborts its read and keeps the new page interactive', async ({ page }) => {
  // Observe the actual fetch signal while the response is held in transit.
  await page.addInitScript(() => {
    const fetch = window.fetch
    window.fetch = (input, init) => {
      if (input === '/api/profile') init?.signal?.addEventListener('abort', () => {
        document.documentElement.dataset.profileAborted = 'yes'
      }, { once: true })
      return fetch(input, init)
    }
  })
  await page.goto('/logs')
  await signIn(page)
  let release!: () => void
  const delay = new Promise<void>(resolve => { release = resolve })
  await page.route('**/api/profile', async route => {
    await delay
    await route.continue()
  })
  const pending = page.waitForRequest(req => req.url().endsWith('/api/profile'))
  await page.getByRole('link', { name: 'Candidate profile' }).click()
  await pending
  await expect(page.getByRole('status', { name: 'Loading profile…' })).toBeVisible()
  await page.getByRole('link', { name: 'System logs' }).click()
  await checkPage(page, 'System logs')
  await expect(page.locator('html')).toHaveAttribute('data-profile-aborted', 'yes')
  release()
})

test('connecting ChatGPT keeps analysis off until the owner saves permissions', async ({ page }) => {
  const origin = process.env.E2E_ORIGIN!
  const connection = {
    origin, configured: true, connected: true, enabled: false, scheduled: false,
    worker_enabled: true, active: 'oaiapp_fixture', accounts: [{id: 'oaiapp_fixture', label: 'Fixture'}],
    models: { example: 'Fixture model' }, model: 'example',
  }
  await page.route('**/api/integrations/chatgpt', route => route.fulfill({ json: connection }))
  await page.route('**/api/integrations/chatgpt/permissions', route => {
    const grant = route.request().postDataJSON()
    expect(grant).toEqual({ included_only_confirmed: true, scheduled: false, model: 'example' })
    connection.enabled = true
    return route.fulfill({json: {enabled: true}})
  })
  await page.goto('/settings')
  await signIn(page)
  await expect(page.getByText('Connected as Fixture. Analysis is off.')).toBeVisible()
  await expect(page.getByLabel('Also allow the worker')).not.toBeChecked()
  await page.getByLabel('I turned off credit use').check()
  await page.getByRole('button', {name: 'Save permissions'}).click()
  await expect(page.getByText('Connected as Fixture. Analysis is enabled.')).toBeVisible()
})
