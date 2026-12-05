import assert from 'node:assert/strict'
import { test } from 'node:test'
import { api, streamChat } from '../src/api.ts'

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
