import type { ChatStreamInput, ErrorResponse } from './contract'

const base = (import.meta.env?.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

async function request(path: string, method: string, body?: unknown, signal?: AbortSignal, accept = 'application/json') {
  let response: Response
  try {
    response = await fetch(base + path, {
      method, signal,
      headers: { Accept: accept, ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('Сетевая ошибка. Проверьте подключение к API.')
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => undefined) as ErrorResponse | undefined
    const detail = payload?.error?.details?.map(item => Object.values(item).map(String).join(' · ')).join('\n')
    const category = {404:'Запись не найдена', 409:'Конфликт', 422:'Ошибка данных'}[response.status as 404 | 409 | 422]
      ?? (response.status >= 500 ? 'Ошибка сервера' : 'Запрос отклонён')
    throw new Error([`${category} (HTTP ${response.status})`, payload?.error?.message, detail].filter(Boolean).join('\n'))
  }
  return response
}

export async function api<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await request(path, method, body, signal)
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('API вернул ответ в неожиданном формате.')
  }
  return response.json()
}

export async function streamChat(path: string, body: ChatStreamInput, signal: AbortSignal, onToken: (text: string) => void) {
  const response = await request(path, 'POST', body, signal, 'text/event-stream')
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new Error('API не открыл поток чата.')
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  let event = ''
  let data: string[] = []
  try {
    while (true) {
      const { value = '', done } = await reader.read()
      buffer += value
      // Keep a trailing CR in the buffer until CRLF can be distinguished from CR.
      const lines = buffer.split(done ? /\r\n|\n|\r/ : /\r\n|\n|\r(?!$)/)
      buffer = lines.pop() ?? ''
      for (const line of lines) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
        if (line !== '') continue
        if (data.length) {
          const payload = JSON.parse(data.join('\n'))
          if (event === 'token' && typeof payload.text === 'string') onToken(payload.text)
          if (event === 'done') return
          if (event === 'error') throw new Error(payload.message || 'Ошибка потока чата.')
        }
        event = ''
        data = []
      }
      if (done) throw new Error('Поток прервался до завершения ответа.')
    }
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}

export const errorMessage = (error: unknown) => error instanceof Error ? error.message : String(error)
