import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import type { InviteLinkPreview } from '../types/invitation'

export interface CreatedInviteLink {
  url: string
  expiresAt: number
}

const tokenPattern = /^[A-Za-z0-9_-]{43}$/

// Приглашение не подтверждается автоматически: start_param — только указатель.
export function getInviteToken(): string | null {
  const tg = window.Telegram?.WebApp
  const param =
    new URLSearchParams(tg?.initData ?? '').get('start_param') ??
    tg?.initDataUnsafe?.start_param ??
    new URLSearchParams(window.location.search).get('tgWebAppStartParam')

  return param?.startsWith('invite_') ? param.slice(7) : null
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : 'Не удалось выполнить запрос'
}

interface ShareProps {
  isTelegram: boolean
  businessConfigured: boolean
  link: CreatedInviteLink | null
  onLink: (link: CreatedInviteLink) => void
}

export function InviteLinkShare({
  isTelegram,
  businessConfigured,
  link,
  onLink,
}: ShareProps) {
  const [creating, setCreating] = useState(false)
  const [notice, setNotice] = useState('')
  const lock = useRef(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const validLink = link && link.expiresAt > Date.now() ? link : null

  async function create() {
    if (!isTelegram || !businessConfigured || lock.current) return
    lock.current = true
    setCreating(true)
    setNotice('')

    try {
      const result = await api.createInviteLink()
      const url = new URL(result.url)

      if (
        url.protocol !== 'https:' ||
        url.hostname !== 't.me' ||
        !/^\/[A-Za-z0-9_]+$/.test(url.pathname) ||
        !/^invite_[A-Za-z0-9_-]{43}$/.test(url.searchParams.get('startapp') ?? '') ||
        !Number.isFinite(result.expires_in) ||
        result.expires_in <= 0
      ) {
        throw new Error('Сервер вернул некорректную ссылку')
      }

      onLink({
        url: result.url,
        expiresAt: Date.now() + result.expires_in * 1000,
      })
    } catch (error) {
      setNotice(messageOf(error))
    } finally {
      lock.current = false
      setCreating(false)
    }
  }

  function currentLink(): string | null {
    if (!link || link.expiresAt <= Date.now()) {
      setNotice('Срок действия ссылки истёк. Создай новую.')
      return null
    }
    return link.url
  }

  function share() {
    const url = currentLink()
    if (!url) return
    const shareUrl = 'https://t.me/share/url?' + new URLSearchParams({
      url,
      text: 'Давай создадим общий огонёк в TrackerBetter! 🔥',
    }).toString()

    try {
      const tg = window.Telegram?.WebApp
      if (tg?.openTelegramLink) {
        tg.openTelegramLink(shareUrl)
      } else {
        const opened = window.open(shareUrl, '_blank', 'noopener,noreferrer')
        // Some clients return null even when opening successfully.
        if (!opened) setNotice('Если окно не открылось, скопируй ссылку.')
      }
    } catch {
      setNotice('Не удалось открыть Telegram. Скопируй ссылку вручную.')
    }
  }

  async function copy() {
    const url = currentLink()
    if (!url) return
    try {
      await navigator.clipboard.writeText(url)
      setNotice('Ссылка скопирована')
    } catch {
      inputRef.current?.focus()
      inputRef.current?.select()
      setNotice('Удерживай выделенную ссылку и выбери «Копировать».')
    }
  }

  return (
    <div className="glass-panel invite-link-panel">
      <h3>Пригласить по ссылке</h3>
      <p className="muted">
        Отправь другу личную ссылку. После его согласия подтверди запрос во входящих приглашениях.
      </p>

      {!isTelegram ? (
        <p className="muted">Создание ссылок доступно внутри Telegram.</p>
      ) : !businessConfigured ? (
        <p className="muted">Сначала подключи Telegram Business к боту.</p>
      ) : validLink ? (
        <>
          <input
            ref={inputRef}
            className="glass-input invite-link-input"
            aria-label="Ссылка приглашения"
            readOnly
            value={validLink.url}
            onFocus={event => event.currentTarget.select()}
          />
          <button type="button" className="primary-button" onClick={share} disabled={creating}>
            Отправить в Telegram
          </button>
          <button type="button" className="invite-secondary-button" onClick={() => void copy()} disabled={creating}>
            Скопировать ссылку
          </button>
          <p className="muted invite-link-hint">Одноразовая ссылка · действует 24 часа</p>
          <button type="button" className="back-button" onClick={() => void create()} disabled={creating}>
            {creating ? 'Создаём...' : 'Создать ещё одну ссылку'}
          </button>
        </>
      ) : (
        <button type="button" className="primary-button" onClick={() => void create()} disabled={creating}>
          {creating ? 'Создаём...' : 'Создать ссылку'}
        </button>
      )}

      {notice && <p className="muted" role="status">{notice}</p>}
    </div>
  )
}

interface PreviewProps {
  token: string
  streaksEnabled: boolean
  businessConfigured: boolean
  busy: boolean
  onSettings: () => void
  onClose: () => void
  onRedeem: (token: string) => Promise<string | null>
}

export function IncomingInviteLink({
  token,
  streaksEnabled,
  businessConfigured,
  busy,
  onSettings,
  onClose,
  onRedeem,
}: PreviewProps) {
  const [preview, setPreview] = useState<InviteLinkPreview | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [sending, setSending] = useState(false)
  const lock = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    setPreview(null)
    setError('')
    setLoading(true)

    if (!tokenPattern.test(token)) {
      setError('Некорректная ссылка приглашения')
      setLoading(false)
      return () => controller.abort()
    }

    api.previewInviteLink(token, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setPreview(data)
      })
      .catch(err => {
        if (!controller.signal.aborted) setError(messageOf(err))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [token, attempt])

  async function redeem() {
    if (busy || lock.current || !preview || !streaksEnabled || !businessConfigured) return
    if (Date.parse(preview.expires_at) <= Date.now()) {
      setError('Срок действия ссылки истёк. Попроси друга создать новую.')
      return
    }
    lock.current = true
    setSending(true)
    setError('')
    try {
      const problem = await onRedeem(token)
      if (problem) setError(problem)
    } catch (err) {
      setError(messageOf(err))
    } finally {
      lock.current = false
      setSending(false)
    }
  }

  const fullName = preview
    ? [preview.first_name, preview.last_name].filter(Boolean).join(' ').trim()
      || (preview.username ? '@' + preview.username : 'Друг')
    : ''

  return (
    <section className="glass-panel invite-preview-panel" aria-label="Приглашение по ссылке">
      <div className="invite-preview-heading">
        <span className="invite-preview-flame" aria-hidden="true">🔥</span>
        <h3>Новый огонёк</h3>
      </div>

      {loading && <p className="muted" role="status">Проверяем приглашение...</p>}

      {preview && (
        <>
          <strong className="invite-preview-name">{fullName}</strong>
          {preview.username && fullName !== '@' + preview.username && (
            <p className="muted invite-link-hint">@{preview.username}</p>
          )}
          <p className="muted">
            Хочет создать общий огонёк. Отправить запрос? Другу нужно будет подтвердить его.
          </p>

          {!businessConfigured ? (
            <p className="muted">Подключи Telegram Business к боту и открой ссылку снова.</p>
          ) : !streaksEnabled ? (
            <>
              <p className="muted">Для участия включи огоньки в профиле.</p>
              <button type="button" className="primary-button" onClick={onSettings}>
                Открыть настройки
              </button>
            </>
          ) : (
            <button type="button" className="primary-button" disabled={busy || sending} onClick={() => void redeem()}>
              {sending ? 'Отправляем...' : 'Отправить запрос'}
            </button>
          )}
        </>
      )}

      {error && (
        <p className="muted" role="alert">{error}</p>
      )}

      {!loading && !preview && tokenPattern.test(token) && (
        <button type="button" className="invite-secondary-button" onClick={() => setAttempt(value => value + 1)}>
          Проверить снова
        </button>
      )}

      <button type="button" className="invite-secondary-button" disabled={busy || sending} onClick={onClose}>
        Закрыть приглашение
      </button>
    </section>
  )
}
