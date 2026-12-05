import { useEffect, useRef, useState } from 'react'
import { api, errorMessage, streamChat } from './api'
import { numberText as fmt } from './model'
import type { ChatMessage, ChatProposal, ScenarioView } from './contract'

export function Chat({ processId, scenarioId, analysisId, dirty, onConfirm, onConfirming }: {
  processId: string; scenarioId?: string; analysisId?: string; dirty: boolean;
  onConfirm: (scenario: ScenarioView) => void;
  onConfirming: (value: boolean) => void;
}) {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [question, setQuestion] = useState('')
  const [turn, setTurn] = useState<{ question: string; answer: string; error?: string }>()
  const [proposal, setProposal] = useState<ChatProposal>()
  const [confirming, setConfirming] = useState(false)
  const [proposalStatus, setProposalStatus] = useState('')
  const confirmRequest = useRef<AbortController | null>(null)
  const [busy, setBusy] = useState(false)
  const current = useRef<AbortController | null>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const close = useRef<HTMLButtonElement>(null)

  useEffect(() => () => {
    const controller = current.current
    current.current = null
    controller?.abort()
    if (confirmRequest.current) {
      confirmRequest.current.abort()
      onConfirming(false)
    }
  }, [onConfirming])
  useEffect(() => { if (open) close.current?.focus() }, [open])

  async function send() {
    const message = question.trim()
    if (!message || current.current || confirmRequest.current) return
    const controller = new AbortController()
    current.current = controller
    setBusy(true)
    setProposal(undefined)
    setProposalStatus('')
    setQuestion('')
    setTurn({ question: message, answer: '' })
    let answer = ''
    try {
      const card = await streamChat(`/processes/${processId}/chat/stream`, {
        message, scenario_id: scenarioId, analysis_id: analysisId, supports_proposals: true,
        history: messages.slice(-20).map(item => ({ ...item, content: item.content.slice(0, 2000) })),
      }, controller.signal, token => {
        answer += token
        if (current.current === controller) setTurn({ question: message, answer })
      })
      if (current.current === controller) {
        setMessages(previous => [...previous, { role: 'user', content: message }, { role: 'assistant', content: answer }])
        setTurn(undefined)
        if (scenarioId && card?.scenario_id === scenarioId) setProposal(card)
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

  async function confirm() {
    if (!proposal || !scenarioId || proposal.scenario_id !== scenarioId || dirty || confirmRequest.current) return
    const controller = new AbortController()
    confirmRequest.current = controller
    setConfirming(true)
    onConfirming(true)
    setProposalStatus('')
    try {
      const updated = await api<ScenarioView>(
        `/scenarios/${scenarioId}/chat-proposals/${encodeURIComponent(proposal.proposal_id)}/confirm`,
        'POST', undefined, controller.signal,
      )
      if (controller.signal.aborted) return
      onConfirm(updated)
      setProposal(undefined)
      setProposalStatus('Предложение применено.')
    } catch (error) {
      if (!controller.signal.aborted) {
        setProposal(undefined)
        setProposalStatus(errorMessage(error))
      }
    } finally {
      confirmRequest.current = null
      if (!controller.signal.aborted) {
        setConfirming(false)
        onConfirming(false)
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
      {proposal && <section className="card stack" aria-label="Предложение чата">
        <h3>Работа · {proposal.step_id.toUpperCase()}</h3>
        <p>{fmt(proposal.before)} → {fmt(proposal.after)} мин</p>
        <p>{proposal.assumption}</p>
        <p>Цикл To-Be: {fmt(proposal.comparison.to_be.cycle_minutes)} мин ·
          условная валовая экономия: {fmt(proposal.comparison.delta.gross_labor_saving_rub_per_month)} ₽/мес.</p>
        {dirty && <p>Сохраните или отмените правки в сравнении, чтобы применить предложение.</p>}
        <div className="row">
          <button className="primary" disabled={dirty || confirming} onClick={() => void confirm()}>Применить</button>
          <button disabled={confirming} onClick={() => { setProposal(undefined); setProposalStatus('Предложение отклонено.') }}>Отклонить</button>
        </div>
      </section>}
      {proposalStatus && <p role="status">{proposalStatus}</p>}
      <form className="stack" onSubmit={event => { event.preventDefault(); void send() }}>
        <label>Вопрос<textarea maxLength={2000} value={question} onChange={event => setQuestion(event.target.value)} disabled={busy}/></label>
        <div className="row">
          <button className="primary" disabled={busy || confirming || !question.trim()}>Отправить</button>
          {busy && <button type="button" onClick={() => current.current?.abort()}>Остановить</button>}
        </div>
      </form>
    </section>}
  </>
}
