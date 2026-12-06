import assert from 'node:assert/strict'
import { test } from 'node:test'
import { api, isStaleScenario, streamChat } from '../src/api.ts'

const body = { message: 'Что изменилось на S2?' }

function sse(text, mime = 'text/event-stream') {
  return new Response(new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(text)) controller.enqueue(Uint8Array.of(byte))
      controller.close()
    },
  }), { headers: { 'Content-Type': mime } })
}

test('SSE восстанавливает UTF-8 и события, разделённые между сетевыми фрагментами', async context => {
  const { signal } = new AbortController()
  const tokens = []
  context.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/test')
    assert.equal(options.method, 'POST')
    assert.equal(options.headers.Accept, 'text/event-stream')
    assert.equal(options.signal, signal)
    assert.deepEqual(JSON.parse(options.body), body)
    return sse('event: token\r\ndata: {"text":"Ожидание"}\r\n\r\n'
      + 'event: token\ndata: {"text":" 36 мин"}\n\nevent: done\rdata: {}\r\r')
  })
  await streamChat('/test', body, signal, token => tokens.push(token))
  assert.equal(tokens.join(''), 'Ожидание 36 мин')
})

for (const [label, createResponse, expected] of [
  ['терминальная ошибка', () => sse('event: error\ndata: {"message":"Ошибка провайдера"}\n\n'), /Ошибка провайдера/],
  ['разрыв без done', () => sse('event: token\ndata: {"text":"…"}\n\n'), /прервался/],
  ['неверный MIME', () => sse('{}', 'text/html'), /не открыл поток/],
]) {
  test(`SSE: ${label}`, async context => {
    context.mock.method(globalThis, 'fetch', async () => createResponse())
    await assert.rejects(streamChat('/test', body, new AbortController().signal, () => {}), expected)
  })
}

test('SSE: отмена передаётся в fetch через AbortSignal', async context => {
  context.mock.method(globalThis, 'fetch', async (_, { signal }) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true })
  }))
  const controller = new AbortController()
  const pending = streamChat('/test', body, controller.signal, () => {})
  controller.abort()
  await assert.rejects(pending, { name: 'AbortError' })
})

test('REST: ошибка валидации сохраняет подробность с идентификатором шага', async context => {
  context.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({
    error: { code: 'DUPLICATE_OVERRIDE', message: 'Для шага задано несколько изменений.', details: [{ step_id: 's2' }] },
  }), { status: 422 }))
  await assert.rejects(api('/test', 'POST', {}), /HTTP 422[\s\S]+Для шага задано несколько изменений\.[\s\S]+s2/)
})

test('SSE возвращает предложение только после done и при opt-in', async context => {
  const proposal = { proposal_id: 'p', scenario_id: 's', step_id: 's2', before: 18, after: 12, assumption: 'Пилот' }
  const candidate = `event: proposal\ndata: ${JSON.stringify(proposal)}\n\n`
  let ending = 'event: done\ndata: {}\n\n'
  context.mock.method(globalThis, 'fetch', async () => sse(candidate + ending))
  const { signal } = new AbortController()
  const run = (supports_proposals) => streamChat('/test', { ...body, supports_proposals }, signal, () => {})
  assert.deepEqual(await run(true), proposal)
  assert.equal(await run(false), undefined)
  ending = 'event: error\ndata: {"message":"Ошибка после карточки"}\n\n'
  await assert.rejects(run(true), /Ошибка после карточки/)
  ending = ''
  await assert.rejects(run(true), /прервался/)
})

test('SSE: повтор без opt-in только после отказа старого Backend', async context => {
  const submitted = []
  const unsupported = { path: ['body', 'supports_proposals'], message: 'Extra inputs are not permitted' }
  const legacyError = details => Response.json({
    error: { code: 'INVALID_REQUEST', message: 'Проверьте поля запроса.', details },
  }, { status: 422 })
  let respond = () => submitted.length === 1 ? legacyError([unsupported]) : sse(
    'event: token\ndata: {"text":"18 мин"}\n\nevent: done\ndata: {}\n\n',
  )
  const request = { ...body, scenario_id: 's', history: [{ role: 'user', content: 'Уточнение' }], supports_proposals: true }
  const { signal } = new AbortController()
  context.mock.method(globalThis, 'fetch', async (_, options) => {
    assert.equal(options.signal, signal)
    assert.equal(options.headers.Accept, 'text/event-stream')
    submitted.push(JSON.parse(options.body))
    return respond()
  })
  const tokens = []
  await streamChat('/test', request, signal, token => tokens.push(token))
  const { supports_proposals, ...legacy } = request
  assert.deepEqual(submitted, [request, legacy])
  assert.deepEqual(tokens, ['18 мин'])

  for (const [details, attempts] of [
    [[unsupported], 2],
    [[{ ...unsupported, message: 'Input should be a valid boolean' }], 1],
    [[unsupported, { path: ['body', 'message'], message: 'Field required' }], 1],
  ]) {
    submitted.length = 0
    respond = () => legacyError(details)
    await assert.rejects(streamChat('/test', request, signal, () => {}), /HTTP 422/)
    assert.equal(submitted.length, attempts)
  }
})

test('REST передаёт версию предпросмотра и различает конфликт сохранения', async context => {
  context.mock.method(globalThis, 'fetch', async (_, options) => {
    assert.equal(options.headers['X-Scenario-Revision'], 'revision-before-edit')
    return Response.json({error: {code: 'SCENARIO_STALE', message: 'Данные изменились.'}}, {status: 409})
  })
  await assert.rejects(api('/scenarios/example', 'PATCH', {}, undefined, 'revision-before-edit'), isStaleScenario)
})
