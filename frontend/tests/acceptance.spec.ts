import { expect, test, type Page, type TestInfo } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { env as processEnv } from 'node:process'
import process from '../../datasets/processes/P001.json' with { type: 'json' }
import second from '../../datasets/processes/P002.json' with { type: 'json' }
import third from '../../datasets/processes/P003.json' with { type: 'json' }
import official from '../../datasets/scenario_P001_to_be.json' with { type: 'json' }

function input(page: Page, label: string, value: unknown, name = 'case.json') {
  return page.getByLabel(label, { exact: true }).setInputFiles({
    name, mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(value)),
  })
}

async function start(page: Page, source: { process_id: string; name: string } = process) {
  await page.goto('/')
  const response = page.waitForResponse(item => item.url().endsWith('/processes/import'))
  await input(page, 'JSON As-Is', source, `${source.process_id}.json`)
  expect((await response).status()).toBe(201)
  await expect(page.getByRole('heading', { name: source.name })).toBeVisible()
}

async function importScenario(page: Page, value: unknown = official, status = 201) {
  const request = page.waitForResponse(item => item.url().endsWith('/scenarios') && item.request().method() === 'POST')
  await input(page, 'JSON To-Be', value)
  const response = await request
  expect(response.status()).toBe(status)
  return response.json()
}

async function analyze(page: Page) {
  await page.getByRole('button', { name: 'Запустить анализ' }).click()
  await expect(page.getByText('Анализ завершён', { exact: true })).toBeVisible()
}

async function fromAnalysis(page: Page, empty = false) {
  const request = page.waitForResponse(item => item.url().endsWith('/scenarios') && item.request().method() === 'POST')
  await page.getByRole('button', { name: empty ? 'Создать To-Be без рекомендаций' : 'Создать To-Be', exact: true }).click()
  const response = await request
  expect(response.status()).toBe(201)
  return response.json()
}

async function preview(page: Page, edit: () => Promise<unknown>) {
  const pending = page.waitForResponse(item => item.url().endsWith('/preview') && item.status() === 200)
  await edit()
  const response = await pending
  await expect(page.getByText('Пересчитан предпросмотр')).toBeVisible()
  return response.json()
}

async function save(page: Page) {
  const pending = page.waitForResponse(item => item.request().method() === 'PATCH')
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  const response = await pending
  expect(response.status()).toBe(200)
  await expect(page.getByText('Правки сохранены')).toBeVisible()
  return response.json()
}

async function readScenario(page: Page, id: string) {
  const response = await page.request.get(`/api/v1/scenarios/${id}`)
  expect(response.status()).toBe(200)
  return response.json()
}

const row = (page: Page, id: string) => page.locator('.step').filter({ has: page.getByText(id, { exact: true }) })
const asIs = (page: Page) => page.getByRole('navigation').getByRole('button', { name: 'As-Is', exact: true })
const evidence = (page: Page, info: TestInfo, name: string) => page.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true })

test('P01–P03: импорт, граф и официальный To-Be', async ({ page }, info) => {
  await start(page)
  expect(await page.locator('.step-id').allTextContents()).toEqual(['s1','s2','s3','s4','s5','s6'])
  await expect(page.locator('.edge')).toHaveCount(5)
  await expect(page.getByText('68 + 245 мин')).toBeVisible()
  await expect(page.getByText('313 мин', { exact: true })).toBeVisible()
  const scenario = await importScenario(page)
  expect(scenario.kpi).toMatchObject({ active_minutes: 42, waiting_minutes: 206, cycle_minutes: 248 })
  expect(scenario.comparison.delta.gross_labor_saving_rub_per_month).toBe(520000)
  await expect(page.getByText('313 → 248 мин')).toBeVisible()
  await expect(page.locator('.edge')).toHaveCount(5)
  await evidence(page, info, 'official-comparison')
  await asIs(page).click()
  await expect(page.getByText('68 + 245 мин')).toBeVisible()
})

test('P04–P05 и DR-01: месячный контекст обеих сторон', async ({ page }, info) => {
  await start(page)
  await analyze(page)
  const { comparison: initial, id } = await fromAnalysis(page)
  await page.getByRole('button', { name: 'Изменить объём и ставку' }).click()
  const volume = await preview(page, () => page.getByLabel('Объём, заявок/мес.').fill('2000'))
  for (const side of ['as_is', 'to_be']) {
    expect(volume.comparison[side].monthly_labor_hours).toBeCloseTo(initial[side].monthly_labor_hours * 2)
    expect(volume.comparison[side].monthly_labor_cost_rub).toBe(initial[side].monthly_labor_cost_rub * 2)
    expect(volume.comparison[side].cycle_minutes).toBe(initial[side].cycle_minutes)
  }
  expect((await readScenario(page, id)).comparison).toEqual(initial)
  await evidence(page, info, 'volume')
  await preview(page, () => page.getByLabel('Объём, заявок/мес.').fill('1000'))
  const rate = await preview(page, () => page.getByLabel('Ставка, ₽/час').fill('1500'))
  for (const side of ['as_is', 'to_be']) {
    expect(rate.comparison[side].monthly_labor_hours).toBe(initial[side].monthly_labor_hours)
    expect(rate.comparison[side].monthly_labor_cost_rub).toBe(initial[side].monthly_labor_cost_rub * 1.25)
    expect(rate.comparison[side].cycle_minutes).toBe(initial[side].cycle_minutes)
  }
  await evidence(page, info, 'hourly-rate')
  await page.getByRole('button', { name: 'Открыть исходный As-Is' }).click()
  await expect(page.getByRole('heading', { name: 'Исходный процесс As-Is' })).toBeVisible()
  await expect(page.locator('.details:visible').filter({ hasText: 'Исходные условия' })
    .getByText(/1\s000 заявок\/мес\. · 1\s200 ₽\/час/)).toBeVisible()
  await page.getByRole('button', { name: 'Сравнение', exact: true }).click()
  await preview(page, () => page.getByRole('button', { name: 'Вернуть исходные условия' }).click())
  expect((await save(page)).comparison.effective_context).toEqual(initial.original_context)
})

test('P06–P08: ошибки импорта и P002', async ({ page }) => {
  await page.goto('/')
  const failures = [
    { fields: { processing_min: -1 }, code: 'PROCESS_SCHEMA' },
    { fields: { next_steps: ['missing'] }, code: 'UNKNOWN_EDGE_TARGET' },
  ]
  for (const { fields, code } of failures) {
    const pending = page.waitForResponse(item => item.url().endsWith('/processes/import'))
    await input(page, 'JSON As-Is', { ...process, steps: [{ ...process.steps[0], ...fields }, ...process.steps.slice(1)] })
    const response = await pending
    expect(response.status()).toBe(422)
    expect((await response.json()).error.code).toBe(code)
    await expect(page.getByRole('alert')).toContainText('HTTP 422')
    await expect(page.getByRole('heading', { name: 'Импорт процесса' })).toBeVisible()
  }
  await page.getByLabel('JSON As-Is', { exact: true }).setInputFiles({
    name: 'broken.json', mimeType: 'application/json', buffer: Buffer.from('{'),
  })
  await expect(page.getByRole('alert')).toContainText('Не удалось прочитать JSON')
  await start(page, second)
  await expect(page.getByText('155 + 525 мин')).toBeVisible()
  await expect(page.getByText('680 мин', { exact: true })).toBeVisible()
})

test('P09: P003, причины отсутствия улучшений и сценарий с нулём предложений', async ({ page }, info) => {
  await start(page, third)
  await analyze(page)
  await expect(page.getByRole('heading', { name: 'Рекомендаций нет' })).toBeVisible()
  await expect(page.getByText(/Максимум активной работы/)).toBeVisible()
  const scenario = await fromAnalysis(page, true)
  expect(scenario.applied_recommendations).toEqual([])
  expect(scenario.comparison.as_is).toEqual(scenario.comparison.to_be)
  await evidence(page, info, 'manual-p003')
})

test('P10, P14, P15: политики и независимые гипотезы в анализе', async ({ page }, info) => {
  await start(page)
  await analyze(page)
  const documentProposal = page.locator('article').filter({ has: page.getByText('S2 · Правила и API', { exact: true }) })
  await expect(documentProposal).toContainText('проверка комплектности')
  await expect(documentProposal).toContainText('вручную подтверждает результат')
  const accepted = await fromAnalysis(page)
  expect(accepted.applied_recommendations.length).toBeGreaterThan(0)
  expect(accepted.assumptions).toEqual([])
  expect(accepted.comparison.to_be).toEqual(accepted.comparison.as_is)
  await row(page, 's4').click()
  await page.getByRole('button', { name: 'Изменить время' }).click()
  await expect(page.getByText('Работа фиксирована политикой ручного выполнения.')).toBeVisible()
  await expect(page.getByLabel('Режим · Работа')).toHaveCount(0)
  await expect(page.getByLabel('Режим · Ожидание')).toBeVisible()
  await evidence(page, info, 'manual-policy')
})

test('P11 и P13: несовместимые поля и неверные идентификаторы To-Be', async ({ page }) => {
  await start(page)
  const [first, ...rest] = official.step_overrides
  for (const body of [
    { ...official, step_overrides: [{ ...first, processing_min: 5, processing_factor: 0.5 }, ...rest] },
    { ...official, step_overrides: [{ ...first, step_id: 'missing' }, ...rest] },
    { ...official, step_overrides: [first, first, ...rest] },
    { ...official, process_id: 'P002' },
  ]) {
    await importScenario(page, body, 422)
    await expect(page.getByRole('alert')).toContainText('HTTP 422')
  }
})

test('P12, DR-02, DR-03: независимые режимы, запись, повторная правка и обратный импорт', async ({ page }, info) => {
  await start(page)
  await analyze(page)
  const initial = await fromAnalysis(page)
  await row(page, 's2').focus()
  await page.keyboard.press('Enter')
  await expect(row(page, 's2')).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Изменить время' }).click()
  await expect(page.getByRole('heading', { name: 'Редактор времени' })).toBeFocused()
  await page.getByLabel('Режим · Работа').selectOption('min')
  await page.getByLabel('Значение · Работа').fill('15')
  await expect(page.getByRole('button', { name: 'Сохранить', exact: true })).toBeDisabled()
  const direct = await preview(page, () => page.getByLabel('Обоснование · Работа').fill('Пилотный замер ручной сверки полей.'))
  expect(direct.graph.nodes[1]).toMatchObject({ processing_min: 15, waiting_min: 40 })
  expect(direct.comparison.delta.monthly_labor_hours_saved).toBe(50)
  expect(direct.comparison.delta.gross_labor_saving_rub_per_month).toBe(60000)
  await save(page)
  await evidence(page, info, 'saved-s2')
  await row(page, 's3').click()
  await expect(row(page, 's3')).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Предыдущий' }).click()
  await expect(row(page, 's2')).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Изменить время' }).click()
  await expect(page.getByLabel('Значение · Работа')).toHaveValue('15')
  await preview(page, () => page.getByLabel('Значение · Работа').fill('14'))
  await page.getByRole('button', { name: 'Отменить правки' }).click()
  await expect(page.getByLabel('Значение · Работа')).toHaveValue('15')
  await page.getByRole('button', { name: 'Скачать JSON' }).click()
  const started = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Скачать файл' }).click()
  const file = await started
  const downloaded = await file.path()
  const exported = JSON.parse(await readFile(downloaded, 'utf8'))
  expect(exported).toEqual((await readScenario(page, initial.id)).parameters)
  const reimported = page.waitForResponse(item => item.url().endsWith('/scenarios') && item.request().method() === 'POST')
  await page.getByLabel('JSON To-Be', { exact: true }).setInputFiles(downloaded)
  const roundTripResponse = await reimported
  expect(roundTripResponse.status()).toBe(201)
  const roundTrip = await roundTripResponse.json()
  expect(roundTrip.parameters).toEqual(exported)
  expect(roundTrip.comparison).toEqual(direct.comparison)
  await page.getByRole('button', { name: 'Изменить время' }).click()
  await page.getByLabel('Режим · Работа').selectOption('factor')
  const factor = await preview(page, () => page.getByLabel('Значение · Работа').fill('0.5'))
  expect(factor.graph.nodes[1]).toMatchObject({ processing_min: 9, waiting_min: 40 })
  await save(page)
  await page.getByRole('button', { name: 'Изменить время' }).click()
  await preview(page, () => page.getByLabel('Обоснование · Работа').fill('Повторная проверка от 18 минут.'))
  expect((await save(page)).graph.nodes[1]).toMatchObject({ processing_min: 9, waiting_min: 40 })
  await page.getByRole('button', { name: 'Изменить время' }).click()
  await page.getByLabel('Режим · Ожидание').selectOption('min')
  await page.getByLabel('Обоснование · Ожидание').fill('')
  await page.getByLabel('Значение · Ожидание').fill('30')
  await expect(page.getByText('Укажите обоснование.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Сохранить', exact: true })).toBeDisabled()
  const waiting = await preview(page, () => page.getByLabel('Обоснование · Ожидание').fill('Выделить окна для разбора очереди.'))
  expect(waiting.graph.nodes[1]).toMatchObject({ processing_min: 9, waiting_min: 30 })
  await evidence(page, info, 'waiting-draft')
})

test('P16: сброс предварительный и явный, исходный снимок неизменен', async ({ page }) => {
  await start(page)
  const snapshot = await (await page.request.get(`/api/v1/processes/${new URL(page.url()).searchParams.get('process')}`)).json()
  const first = await importScenario(page)
  const reset = await preview(page, () => page.getByRole('button', { name: 'Сбросить сценарий' }).click())
  expect(reset.comparison.to_be).toEqual(snapshot.kpi)
  expect((await readScenario(page, first.id)).parameters).toEqual(first.parameters)
  expect((await save(page)).parameters.step_overrides).toEqual([])
  expect(await (await page.request.get(`/api/v1/processes/${snapshot.id}`)).json()).toEqual(snapshot)
})

test('SSE: вопрос, уточнение, ошибка HTTP, отмена и смена процесса', async ({ page }, info) => {
  await start(page)
  const legacy = processEnv.CHAT_LEGACY_API === '1'
  const scenario = await importScenario(page)
  await page.getByRole('button', { name: 'Чат', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Свернуть' })).toBeFocused()
  async function ask(question: string) {
    await page.getByLabel('Вопрос').fill(question)
    const pending = page.waitForResponse(item => item.url().endsWith('/chat/stream')
      && (!legacy || !Object.hasOwn(item.request().postDataJSON(), 'supports_proposals')))
    const rejectedOptIn = legacy ? page.waitForResponse(item => item.url().endsWith('/chat/stream')
      && item.request().postDataJSON().supports_proposals === true) : undefined
    await page.getByRole('button', { name: 'Отправить' }).click()
    if (rejectedOptIn) expect((await rejectedOptIn).status()).toBe(422)
    const response = await pending
    expect(response.status()).toBe(200)
    expect(response.headers()['content-type']).toContain('text/event-stream')
    const body = await response.text()
    expect(body).toContain('event: token')
    expect(body).toContain('event: done')
    await expect(page.getByRole('button', { name: 'Остановить' })).toHaveCount(0)
    return response.request().postDataJSON()
  }
  await ask('Сколько ожидания на S2 в исходном As-Is?')
  await expect(page.locator('.chat-log .assistant').nth(0)).toContainText('ожидание — 40 мин')
  const followup = await ask('А сколько активной работы на S2?')
  await expect(page.locator('.chat-log .assistant').nth(1)).toContainText('активная работа — 18 мин')
  await expect(page.locator('.chat-log .assistant').nth(1)).not.toContainText('To-Be')
  expect(followup.history).toHaveLength(2)
  expect(followup.scenario_id).toBe(scenario.id)
  await expect(page.locator('.chat-log .assistant')).toHaveCount(2)
  await evidence(page, info, 'live-sse')
  const rejected = await page.request.post(`/api/v1/processes/${scenario.process_id}/chat/stream`, {
    data: { scenario_id: '00000000-0000-0000-0000-000000000001', message: 'Что изменилось на S2?' },
  })
  expect(rejected.status()).toBe(404)
  // Delay the browser transport so the local provider cannot finish before cancellation.
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Network.emulateNetworkConditions', {
    offline: false, latency: 800, downloadThroughput: -1, uploadThroughput: -1,
  })
  await page.getByLabel('Вопрос').fill('Объясни расчёт по S2')
  await page.getByRole('button', { name: 'Отправить' }).click()
  await page.getByRole('button', { name: 'Остановить' }).click()
  await cdp.detach()
  await expect(page.getByText('Ответ остановлен')).toBeVisible()
  expect(await readScenario(page, scenario.id)).toEqual(scenario)
  await page.getByRole('button', { name: 'Свернуть' }).click()
  await expect(page.getByRole('button', { name: 'Чат', exact: true })).toBeFocused()
  await page.getByRole('button', { name: 'К импорту процессов' }).click()
  await input(page, 'JSON As-Is', third)
  await page.getByRole('button', { name: 'Чат', exact: true }).click()
  await expect(page.locator('.chat-log p')).toHaveCount(0)
})

test('границы графа: один и тридцать шагов в узком окне', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  for (const count of [1, 30]) {
    const source = { ...process, steps: Array.from({ length: count }, (_, index) => {
      const { error_rate: _errorRate, ...template } = process.steps[0]
      return {
        ...template,
        step_id: `long-${index + 1}`,
        name: `Шаг ${index + 1} с длинным названием для проверки переноса строки`,
        next_steps: index + 1 < count ? [`long-${index + 2}`] : [],
      }
    }) }
    await start(page, source)
    await expect(page.locator('.step')).toHaveCount(count)
    await expect(page.locator('.edge')).toHaveCount(count - 1)
    await page.locator('.step').last().focus()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Доля ошибок: неизвестна')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  }
})

test('SSE proposal: отклонение, черновик, подтверждение и обновление To-Be', async ({ page }, info) => {
  test.skip(processEnv.CHAT_PROPOSAL_PROBE !== '1', 'Требуется Backend с тестовым провайдером chat_proposal_probe.')
  await start(page)
  const scenario = await importScenario(page)
  await page.getByRole('button', { name: 'Чат', exact: true }).click()
  const card = page.getByRole('region', { name: 'Предложение чата' })

  async function ask(minutes = 12) {
    await page.getByLabel('Вопрос').fill(JSON.stringify({
      step_id: 's2', processing_min: minutes, processing_assumption: 'Пилот ручной сверки.',
    }))
    const pending = page.waitForResponse(item => item.url().endsWith('/chat/stream'))
    await page.getByRole('button', { name: 'Отправить' }).click()
    const stream = await pending
    expect(stream.status()).toBe(200)
    expect(stream.request().postDataJSON().supports_proposals).toBe(true)
    expect(stream.headers()['content-type']).toContain('text/event-stream')
    await expect(card).toBeVisible()
    await expect(card).toContainText('Пилот ручной сверки.')
  }

  await ask()
  await page.getByRole('button', { name: 'Отклонить' }).click()
  await expect(card).toHaveCount(0)
  expect(await readScenario(page, scenario.id)).toEqual(scenario)

  await ask()
  await page.getByRole('button', { name: 'Свернуть' }).click()
  await page.getByRole('button', { name: 'Изменить объём и ставку' }).click()
  await preview(page, () => page.getByLabel('Объём, заявок/мес.').fill('2000'))
  await page.getByRole('button', { name: 'Чат', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Применить' })).toBeDisabled()
  await expect(page.getByLabel('Объём, заявок/мес.')).toHaveValue('2000')
  await page.getByRole('button', { name: 'Свернуть' }).click()
  await page.getByRole('button', { name: 'Отменить правки' }).click()
  await page.getByRole('button', { name: 'Чат', exact: true }).click()
  const cardText = await card.innerText()
  await evidence(page, info, 'chat-proposal-probe')

  const pending = page.waitForResponse(item => item.url().includes('/chat-proposals/') && item.url().endsWith('/confirm'))
  await page.getByRole('button', { name: 'Применить' }).click()
  const response = await pending
  expect(response.status()).toBe(200)
  expect(response.request().postData()).toBeNull()
  const updated = await response.json()
  expect(cardText).toContain(String(updated.comparison.to_be.cycle_minutes).replace('.', ','))
  expect(updated.graph.nodes[1].processing_min).toBe(12)
  await expect(page.getByText('Предложение применено.')).toBeVisible()
  expect(await readScenario(page, scenario.id)).toEqual(updated)
  await page.getByRole('button', { name: 'Свернуть' }).click()
  await row(page, 's2').click()
  await expect(row(page, 's2')).toContainText('12 +')

  await page.getByRole('button', { name: 'Чат', exact: true }).click()
  await ask(13)
  const changed = await page.request.patch(`/api/v1/scenarios/${scenario.id}`, {
    data: { comparison_context: { monthly_volume: 999 } },
  })
  expect(changed.status()).toBe(200)
  await page.getByRole('button', { name: 'Применить' }).click()
  await expect(page.getByText(/Конфликт \(HTTP 409\)/)).toBeVisible()
  expect(await readScenario(page, scenario.id)).toEqual(await changed.json())
})

test('FE-DR-01–03: действия с клавиатуры и независимая колонка KPI', async ({ page }, info) => {
  await start(page)
  const scenario = structuredClone(official)
  const rationale = 'Специалист сверяет извлечённые поля, проверяет комплектность и подтверждает передачу. '.repeat(22).trim()
  scenario.step_overrides.find(step => step.step_id === 's2')!.rationale = rationale
  await importScenario(page, scenario)
  await row(page, 's2').click()
  const graph = page.locator('.graph')
  const kpis = page.locator('.comparison-kpis')
  const technology = page.getByText('Технология и обоснование', { exact: true })
  const card = page.locator('.details:visible')
  const bounds = async () => ({ graph: (await graph.boundingBox())!, kpis: (await kpis.boundingBox())! })
  await kpis.getByText('Все показатели и дельты').click()

  for (const width of [1280, 1600]) {
    await page.setViewportSize({ width, height: 720 })
    const before = await bounds()
    const gap = before.kpis.y - before.graph.y - before.graph.height
    expect(gap).toBeGreaterThanOrEqual(12)
    expect(gap).toBeLessThanOrEqual(24)
    expect(before.kpis.width).toBe(before.graph.width)
    if (width === 1280) await evidence(page, info, 'comparison-technology-collapsed')
    await technology.click()
    await expect(card.getByText(rationale, { exact: true })).toBeVisible()
    expect((await bounds()).kpis.y).toBeCloseTo(before.kpis.y, 0)
    if (width === 1280) await evidence(page, info, 'comparison-technology-expanded')
    await technology.click()
  }

  for (const [action, title] of [
    ['Изменить время', 'Редактор времени'],
    ['Изменить технологию', 'Выбор технологии'],
    ['Изменить объём и ставку', 'Условия сравнения'],
  ]) {
    const trigger = card.getByRole('button', { name: action, exact: true })
    await trigger.focus()
    const before = await bounds()
    await page.keyboard.press('Enter')
    await expect(card.getByRole('heading', { name: title })).toBeFocused()
    expect((await bounds()).kpis.y).toBeCloseTo(before.kpis.y, 0)
    await page.keyboard.press('Tab')
    await expect(card.getByRole('button', { name: 'Закрыть' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(trigger).toBeFocused()
    await expect(page.getByText(/Черновик · не сохранён/)).toHaveCount(0)
  }

  await card.getByRole('button', { name: 'Следующий' }).click()
  await expect(row(page, 's3')).toHaveAttribute('aria-pressed', 'true')
  await card.getByRole('button', { name: 'Предыдущий' }).click()
  await expect(row(page, 's2')).toHaveAttribute('aria-pressed', 'true')
  await row(page, 's4').click()
  await card.getByRole('button', { name: 'Изменить время' }).click()
  await expect(card.getByText('Работа фиксирована политикой ручного выполнения.')).toBeVisible()
  await card.getByRole('button', { name: 'Закрыть' }).click()
  await row(page, 's2').click()

  await page.setViewportSize({ width: 390, height: 720 })
  await expect(kpis.getByRole('table')).toBeVisible()
  await expect(kpis.getByRole('cell').first()).toHaveCSS('text-align', 'right')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  const summary = kpis.locator('summary')
  await summary.focus()
  await page.keyboard.press('Tab')
  await expect(card.getByRole('button', { name: 'Изменить время', exact: true })).toBeFocused()
  await evidence(page, info, 'comparison-kpi-390')
})
