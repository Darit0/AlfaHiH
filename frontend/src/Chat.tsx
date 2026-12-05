import { useEffect, useRef, useState } from 'react'
import { errorMessage, streamChat } from './api'
import type { ChatMessage } from './contract'

export function Chat({ processId, scenarioId, analysisId }: { processId: string; scenarioId?: string; analysisId?: string }) {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [question, setQuestion] = useState('')
  const [turn, setTurn] = useState<{ question: string; answer: string; error?: string }>()
  const [busy, setBusy] = useState(false)
  const current = useRef<AbortController | null>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const close = useRef<HTMLButtonElement>(null)

  useEffect(() => () => { const controller = current.current; current.current = null; controller?.abort() }, [])
  useEffect(() => { if (open) close.current?.focus() }, [open])

  async function send() {
    const message = question.trim()
    if (!message || current.current) return
    const controller = new AbortController()
    current.current = controller
    setBusy(true)
    setQuestion('')
    setTurn({ question: message, answer: '' })
    let answer = ''
    try {
      await streamChat(`/processes/${processId}/chat/stream`, {
        message, scenario_id: scenarioId, analysis_id: analysisId,
        history: messages.slice(-20).map(item => ({ ...item, content: item.content.slice(0, 2000) })),
      }, controller.signal, token => {
        answer += token
        if (current.current === controller) setTurn({ question: message, answer })
      })
      if (current.current === controller) {
        setMessages(previous => [...previous, { role: 'user', content: message }, { role: 'assistant', content: answer }])
        setTurn(undefined)
      }
    } catch (error) {
      if (current.current === controller) {
        setTurn({ question: message, answer, error: controller.signal.aborted ? 'Ответ остановлен' : errorMessage(error) })
        setQuestion(message)
      }
    } finally {
      if (current.current === controller) {
        current.current = null
        setBusy(false)
      }
    }
  }

  return <>
    <button className="chat-toggle" ref={toggle} aria-expanded={open} hidden={open} onClick={() => setOpen(true)}>Чат</button>
    {open && <section className="card chat" aria-label="Чат по процессу">
      <div className="row spread"><h2>Чат по процессу</h2><button ref={close} onClick={() => {
        setOpen(false)
        requestAnimationFrame(() => toggle.current?.focus())
      }}>Свернуть</button></div>
      <p className="muted">{scenarioId ? 'Контекст: сохранённый To-Be' : 'Контекст: As-Is'}</p>
      <div className="chat-log" role="log" aria-label="Диалог">
        {messages.map((message, index) => <p className={message.role} key={index}>{message.content}</p>)}
        {turn && <><p className="user">{turn.question}</p><p className="assistant">{turn.answer || (busy ? 'Ожидаем ответ…' : '')}</p>
          {turn.error && <p role="status">{turn.error}</p>}</>}
      </div>
      <form className="stack" onSubmit={event => { event.preventDefault(); void send() }}>
        <label>Вопрос<textarea maxLength={2000} value={question} onChange={event => setQuestion(event.target.value)} disabled={busy}/></label>
        <div className="row">
          <button className="primary" disabled={busy || !question.trim()}>Отправить</button>
          {busy && <button type="button" onClick={() => current.current?.abort()}>Остановить</button>}
        </div>
      </form>
    </section>}
  </>
}
