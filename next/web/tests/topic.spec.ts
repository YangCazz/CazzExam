import { expect, test } from '@playwright/test'

const topic = 'cross-service-consistency'
const outboxSlug = 'transactional-outbox'
const chapterSlugs = [
  'service-decomposition',
  'transaction-consistency',
  'transactional-outbox',
  'idempotency',
]

// Each test gets a fresh browser context; the configured web server pairs with
// its isolated in-memory API. This test never calls a live endpoint or account.
test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })

test('topic reading history and practice restoration stay isolated', async ({ page, context }) => {
  let answerPosts = 0
  page.on('request', request => {
    if (request.method() === 'POST' && new URL(request.url()).pathname.endsWith('/answer')) answerPosts += 1
  })

  await page.goto('/#')
  const searchbox = page.getByRole('textbox', { name: '搜索问题、概念或主题', exact: true })
  await searchbox.fill('数据已提交但通知失败怎么办')
  await searchbox.press('Enter')
  await expect(page.getByRole('heading', { name: '搜索结果', exact: true })).toBeVisible()

  const outboxCard = page
    .locator('.concept-card')
    .filter({ has: page.getByRole('heading', { name: '事务发件箱', exact: true }) })
  await expect(outboxCard).toHaveCount(1)
  await expect(outboxCard).toBeVisible()

  const noteBox = page.getByRole('textbox', { name: '学习笔记', exact: true })
  const markRead = page.waitForResponse(response =>
    response.request().method() === 'PATCH' &&
    new URL(response.url()).pathname === `/api/v1/study/${outboxSlug}`,
  )
  await outboxCard.click()
  await expect(page.getByRole('heading', { name: '事务发件箱', level: 1 })).toBeVisible()
  await markRead
  // The note form only renders after the mark-read PATCH has been persisted.
  await expect(noteBox).toBeEditable()

  await page.goto('/#/')
  const resume = page.getByRole('region', { name: '接着读' })
  await expect(resume.getByRole('link', { name: /事务发件箱/ })).toBeVisible()

  const subject = page.locator('.toolbar-subject select')
  await expect(subject).toBeEnabled()
  await subject.selectOption('network-planner')
  await expect(page).toHaveURL(/qualification=network-planner/)
  await expect(page.getByRole('heading', { name: '还没有找到这个方向', exact: true })).toBeVisible()
  await expect(resume.getByRole('link', { name: /事务发件箱/ })).toBeVisible()

  await subject.selectOption('architect')
  const topicLink = page.getByRole('link', { name: /跨服务一致性/ })
  await expect(topicLink).toBeVisible()
  await topicLink.click()
  await expect(page.getByRole('heading', { name: '跨服务一致性', level: 1 })).toBeVisible()

  const chapterLinks = page.locator('main a[href^="#/concept/"][href*="topic=' + topic + '"]')
  await expect(chapterLinks).toHaveCount(4)
  for (const slug of chapterSlugs) {
    const chapterLink = page.locator(`main a[href^="#/concept/${slug}?"][href*="topic=${topic}"]`)
    await expect(chapterLink).toHaveCount(1)
    await expect(chapterLink).toBeVisible()
  }

  const start = page.getByRole('link', { name: /开始.*练习/ })
  await expect(start).toHaveAttribute('href', new RegExp(`topic=${topic}`))
  await start.click()
  await expect(page).toHaveURL(url => {
    const [path, query] = url.hash.split('?')
    return path === '#/practice' && new URLSearchParams(query).get('topic') === topic
  })
  await expect(page.getByRole('heading', { name: '跨服务一致性', level: 1 })).toBeVisible()

  const radios = page.getByRole('radio')
  await expect(radios.first()).toBeVisible()
  await radios.first().check()
  await expect(radios.first()).toBeChecked()
  const selectedValue = await radios.first().inputValue()
  const selectedIndex = await radios.evaluateAll(inputs =>
    inputs.findIndex(input => (input as HTMLInputElement).checked),
  )
  await expect(page.getByRole('button', { name: '提交答案', exact: true })).toBeEnabled()
  expect(answerPosts).toBe(0)

  // Wait until the selection is durable in storage before closing the page.
  await expect.poll(() => page.evaluate(selected => {
    try {
      for (let index = 0; index < localStorage.length; index += 1) {
        const key = localStorage.key(index)
        if (!key?.startsWith('cazzexam.topic-practice.v1:')) continue
        const raw = localStorage.getItem(key)
        if (!raw) continue
        if ((JSON.parse(raw) as { selected?: string }).selected === selected) return true
      }
    } catch {
      return false
    }
    return false
  }, selectedValue)).toBe(true)

  await page.close()

  const restored = await context.newPage()
  await restored.goto('/#/')
  const continueLink = restored.getByRole('link', { name: '继续练习', exact: true })
  await expect(continueLink).toBeVisible()
  await continueLink.click()
  await expect(restored).toHaveURL(url => {
    const [path, query] = url.hash.split('?')
    return path === '#/practice' && new URLSearchParams(query).get('topic') === topic
  })
  const restoredRadios = restored.getByRole('radio')
  await expect(restoredRadios.nth(selectedIndex)).toBeChecked()
  await expect(restoredRadios.nth(selectedIndex)).toHaveValue(selectedValue)
  await expect(restored.getByRole('button', { name: '提交答案', exact: true })).toBeEnabled()
})
