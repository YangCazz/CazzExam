import { expect, test } from '@playwright/test'

const serviceSlug = 'service-decomposition'
const servicePath = `/#/concept/${serviceSlug}`

test('a study note and bookmark survive reload and can be exported or removed', async ({ page }) => {
  const note = '先划清数据所有权，再决定是否拆分部署。'
  await page.goto(servicePath)
  const savedButton = page.getByRole('button', { name: '收藏', exact: true })
  const noteBox = page.getByRole('textbox', { name: '学习笔记', exact: true })
  const saveNote = page.getByRole('button', { name: '保存笔记', exact: true })

  await expect(savedButton).toHaveAttribute('aria-pressed', 'false')
  await savedButton.click()
  await expect(page.getByRole('button', { name: '已收藏', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await noteBox.fill(note)
  await saveNote.click()
  await expect(page.getByText('笔记已保存', { exact: true })).toBeVisible()

  await page.reload()
  await expect(noteBox).toHaveValue(note)
  await expect(page.getByRole('button', { name: '已收藏', exact: true })).toHaveAttribute('aria-pressed', 'true')
  const navigation = page.getByRole('navigation', { name: '主要导航' })
  await navigation.getByRole('link', { name: '学习记录', exact: true }).click()
  await expect(page.getByRole('heading', { name: '学习记录', level: 1 })).toBeVisible()
  await page.getByRole('button', { name: '收藏', exact: true }).click()
  await expect(page.getByRole('link', { name: '服务拆分', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '笔记', exact: true }).click()
  await expect(page.getByText(note, { exact: true })).toBeVisible()

  const downloadEvent = page.waitForEvent('download')
  await page.getByRole('button', { name: '下载学习记录', exact: true }).click()
  const download = await downloadEvent
  expect(download.suggestedFilename()).toMatch(/\.json$/)
  const stream = await download.createReadStream()
  let body = ''
  stream.setEncoding('utf8')
  for await (const chunk of stream) body += chunk
  expect(JSON.parse(body)).toMatchObject({
    entries: expect.arrayContaining([expect.objectContaining({ slug: serviceSlug, saved: true, note })]),
  })

  await page.getByRole('link', { name: '服务拆分', exact: true }).click()
  await noteBox.clear()
  await saveNote.click()
  await expect(page.getByText('笔记已删除', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '已收藏', exact: true }).click()
  await expect(savedButton).toHaveAttribute('aria-pressed', 'false')
  await page.reload()
  await expect(noteBox).toHaveValue('')
  await expect(savedButton).toHaveAttribute('aria-pressed', 'false')

  await navigation.getByRole('link', { name: '学习记录', exact: true }).click()
  await page.getByRole('button', { name: '笔记', exact: true }).click()
  await expect(page.getByRole('link', { name: '服务拆分', exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: '最近阅读', exact: true }).click()
  await expect(page.getByRole('link', { name: '服务拆分', exact: true })).toBeVisible()
})

test('a failed note save keeps the draft for retry', async ({ page }) => {
  const slug = 'idempotency'
  const api = `**/api/v1/study/${slug}`
  await page.goto(`/#/concept/${slug}`)
  const noteBox = page.getByRole('textbox', { name: '学习笔记', exact: true })
  const saveNote = page.getByRole('button', { name: '保存笔记', exact: true })
  await expect(noteBox).toBeEditable()
  const sample = '幂等键应绑定请求主体与业务作用域。'
  const note = await noteBox.inputValue() === sample ? '同一次重试保持原键。' : sample
  await noteBox.fill(note)
  await page.route(api, async route => {
    if (route.request().method() === 'PATCH' && route.request().postDataJSON()?.note === note) {
      await route.fulfill({ status: 503, json: { detail: 'temporary outage' } })
      return
    }
    await route.continue()
  })

  await saveNote.click()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(noteBox).toHaveValue(note)
  await expect(page.getByText('笔记已保存', { exact: true })).toHaveCount(0)
  await page.reload()
  await expect(noteBox).toHaveValue(note)
  await page.unroute(api)

  await saveNote.click()
  await expect(page.getByText('笔记已保存', { exact: true })).toBeVisible()
  await page.reload()
  await expect(noteBox).toHaveValue(note)
})

test.describe('390px touch context', () => {
  test.use({ viewport: { width: 390, height: 900 }, isMobile: true, hasTouch: true })

  test('concept practice resumes after reload and clears a corrected question from review', async ({ page, request }) => {
    const studyApi = '/api/v1/study'
    const initialResponse = await request.get(studyApi)
    expect(initialResponse.ok()).toBeTruthy()
    const initial = (await initialResponse.json()).practice as { answered: number; correct: number }

    await page.goto(servicePath)
    await page.getByRole('link', { name: '去练习此概念', exact: true }).tap()
    await expect(page).toHaveURL(/#\/practice(?:\?|\/).*service-decomposition/)
    await expect(page.getByRole('heading', { name: '自由练习', level: 1 })).toBeVisible()
    const submit = page.getByRole('button', { name: '提交答案', exact: true })
    await expect(submit).toBeDisabled()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy()

    // Let the server save the first answer, then lose that response in the browser.
    let firstAnswerStatus: number | undefined
    await page.route('**/api/v1/practice/service-boundary/answer', async route => {
      const committed = await route.fetch()
      firstAnswerStatus = committed.status()
      await committed.dispose()
      await route.abort('failed')
    }, { times: 1 })
    const incorrectOption = page.getByRole('radio', { name: '让排期和通知各维护一份号源，并定时对齐', exact: true })
    await incorrectOption.tap()
    await submit.tap()
    await expect(page.getByRole('alert')).toContainText('未收到作答结果')
    expect(firstAnswerStatus).toBe(200)
    await page.reload()
    await expect(incorrectOption).toBeChecked()
    await page.getByRole('button', { name: '重试提交', exact: true }).tap()
    await expect(page.getByRole('heading', { name: '回答有误', exact: true })).toBeVisible()
    await expect(page.getByText(/通知实现可以独立变化，预约约束仍由排期模块负责/)).toBeVisible()
    await page.reload()
    await expect(page.getByRole('heading', { name: '回答有误', exact: true })).toBeVisible()
    await page.getByRole('button', { name: '下一题', exact: true }).tap()

    await expect(submit).toBeDisabled()
    await page.getByRole('radio', { name: '保留在同一进程，先划清业务模块与数据所有权', exact: true }).tap()
    await submit.tap()
    await expect(page.getByRole('heading', { name: '正确', exact: true })).toBeVisible()
    await expect(page.getByText(/先在同一进程中厘清数据所有权/)).toBeVisible()
    await page.getByRole('button', { name: '查看本轮结果', exact: true }).tap()
    await expect(page.getByRole('heading', { name: '本轮练习完成', exact: true })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy()

    const navigation = page.getByRole('navigation')
    await navigation.getByRole('link', { name: '学习记录', exact: true }).tap()
    await expect(page.getByRole('heading', { name: '学习记录', level: 1 })).toBeVisible()
    const stats = page.getByText(`已作答 ${initial.answered + 2} 次，答对 ${initial.correct + 1} 次。`, { exact: true })
    await expect(stats).toBeVisible()
    const reloadedStudy = page.waitForResponse(response =>
      response.url().endsWith(studyApi) && response.request().method() === 'GET',
    )
    await page.reload()
    expect(await (await reloadedStudy).json()).toMatchObject({
      practice: { answered: initial.answered + 2, correct: initial.correct + 1 },
    })
    await expect(page.getByRole('heading', { name: '练习记录', level: 2 })).toBeVisible()
    await expect(stats).toBeVisible()
    await page.setViewportSize({ width: 320, height: 840 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy()

    const questionPrompt = /预约平台想独立更换短信供应商/
    const reviewLink = page.getByRole('link', { name: questionPrompt })
    await expect(page.getByRole('heading', { name: '错题回练' })).toBeVisible()
    await reviewLink.tap()
    await expect(page).toHaveURL(/#\/practice\?question=service-boundary(?:&review=[^&]+)?$/)
    await expect(page.getByRole('heading', { name: '错题回练', level: 1 })).toBeVisible()
    await expect(page.getByRole('heading', { name: questionPrompt })).toBeVisible()
    await page.getByRole('radio', { name: '由排期模块管理号源，通知模块管理发送状态', exact: true }).tap()
    await submit.tap()
    await expect(page.getByRole('heading', { name: '正确', exact: true })).toBeVisible()
    await page.getByRole('button', { name: '查看本轮结果', exact: true }).tap()
    await page.getByRole('link', { name: '查看学习记录', exact: true }).tap()
    await expect(page.getByText(`已作答 ${initial.answered + 3} 次，答对 ${initial.correct + 2} 次。`, { exact: true })).toBeVisible()
    await expect(reviewLink).toHaveCount(0)
  })
})
