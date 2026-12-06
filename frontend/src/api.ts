import type { ChatProposal, ChatStreamInput, ErrorResponse } from './contract'

const base = (import.meta.env?.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

class ApiResponseError extends Error {
  readonly status: number
  readonly payload?: ErrorResponse

  constructor(message: string, status: number, payload?: ErrorResponse) {
    super(message)
    this.status = status
    this.payload = payload
  }
}

export function isStaleScenario(error: unknown) {
  return error instanceof ApiResponseError && error.status === 409 && error.payload?.error.code === 'SCENARIO_STALE'
}

function isUnsupportedProposals(error: unknown) {
  if (!(error instanceof ApiResponseError) || error.status !== 422) return false
  const validation = error.payload?.error
  const details = validation?.details
  if (validation?.code !== 'INVALID_REQUEST' || !Array.isArray(details) || details.length !== 1) return false
  const detail = details[0]
  return detail?.message === 'Extra inputs are not permitted'
    && Array.isArray(detail.path) && detail.path.length === 2
    && detail.path[0] === 'body' && detail.path[1] === 'supports_proposals'
}

async function request(path: string, method: string, body?: unknown, signal?: AbortSignal, accept = 'application/json', revision?: string) {
  let response: Response
  try {
    response = await fetch(base + path, {
      method, signal,
      headers: { Accept: accept, ...(revision ? { 'X-Scenario-Revision': revision } : {}), ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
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
    throw new ApiResponseError(
      [`${category} (HTTP ${response.status})`, payload?.error?.message, detail].filter(Boolean).join('\n'),
      response.status, payload,
    )
  }
  return response
}

export async function api<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal, revision?: string): Promise<T> {
  const response = await request(path, method, body, signal, 'application/json', revision)
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('API вернул ответ в неожиданном формате.')
  }
  return response.json()
}

export async function streamChat(path: string, body: ChatStreamInput, signal: AbortSignal, onToken: (text: string) => void) {
  const { supports_proposals, ...legacyBody } = body
  let acceptProposal = supports_proposals === true
  let response: Response
  try {
    response = await request(path, 'POST', body, signal, 'text/event-stream')
  } catch (error) {
    if (!acceptProposal || !isUnsupportedProposals(error)) throw error
    signal.throwIfAborted()
    acceptProposal = false
    response = await request(path, 'POST', legacyBody, signal, 'text/event-stream')
  }
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new Error('API не открыл поток чата.')
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let proposal: ChatProposal | undefined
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
          if (event === 'proposal' && acceptProposal) proposal = payload
          if (event === 'done') return proposal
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
