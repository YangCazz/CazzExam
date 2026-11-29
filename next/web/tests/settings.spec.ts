import { expect, test } from '@playwright/test'

test('a local account can sign in and out without mixing guest and account notes', async ({ page }) => {
  const concept = '/#/concept/observability'
  const note = page.getByRole('textbox', { name: '学习笔记', exact: true })
  const settings = page.getByRole('link', { name: /^账户/ })
  const username = '测试学员'
  const password = 'practice-test-password'
  const guestDraft = '访客的未保存笔记'
  const privateNote = '账户自己的笔记'

  await page.goto(concept)
  await note.fill(guestDraft)
  await settings.click()
  await expect(page.getByRole('heading', { name: '账户', exact: true })).toBeFocused()
  await page.getByRole('button', { name: '创建账户', exact: true }).click()
  await page.getByLabel('用户名', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '创建账户', exact: true }).click()
  await expect(page.getByText('账户已创建，当前已登录。')).toBeVisible()

  await page.goto(concept)
  await expect(note).toHaveValue('')
  await note.fill(privateNote)
  await page.getByRole('button', { name: '保存笔记', exact: true }).click()
  await expect(page.getByText('笔记已保存', { exact: true })).toBeVisible()
  await settings.click()
  await page.getByRole('button', { name: '退出登录', exact: true }).click()
  await expect(page.getByText('已退出，当前显示访客记录。')).toBeVisible()

  await page.goto(concept)
  await expect(note).toHaveValue(guestDraft)
  await settings.click()
  await page.getByLabel('用户名', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByText('已登录。', { exact: true })).toBeVisible()
  await page.goto(concept)
  await expect(note).toHaveValue(privateNote)
})

test('on mobile subject switching filters practice and theme changes persist', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  const subject = page.getByRole('combobox', { name: '科目', exact: true })
  const mobileNav = page.getByRole('navigation', { name: '手机导航' })
  await subject.selectOption('systems-analyst')
  await expect(page.locator('.concept-card')).toHaveCount(1)
  await expect(page.locator('.concept-card')).toContainText('质量属性场景')
  await mobileNav.getByRole('link', { name: '自由练习', exact: true }).click()
  await expect(page).toHaveURL(/#\/practice\?qualification=systems-analyst$/)
  await expect(page.getByText('第 1 题，共 2 题', { exact: true })).toBeVisible()
  await subject.selectOption('network-planner')
  await expect(page.getByRole('heading', { name: '这个科目暂无练习' })).toBeVisible()

  await page.getByRole('button', { name: '切换到深色主题', exact: true }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.goto('/')
  await expect(subject).toHaveValue('network-planner')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.getByRole('link', { name: '设置', exact: true }).click()
  await expect(page.getByRole('radio', { name: '深色', exact: true })).toBeChecked()
  await page.emulateMedia({ colorScheme: 'light' })
  const system = page.getByRole('radio', { name: '跟随系统', exact: true })
  await system.focus()
  await system.press('Space')
  await expect(system).toBeChecked()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})
