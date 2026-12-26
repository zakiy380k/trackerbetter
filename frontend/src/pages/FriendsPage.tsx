import { useState } from 'react'
import type { Invitation } from '../types/invitation'
import { InviteLinkShare, type CreatedInviteLink } from '../components/InviteLinks'


interface FriendsPageProps {
  invitations: Invitation[]
  isTelegram: boolean
  businessConfigured: boolean
  inviteLink: CreatedInviteLink | null
  onInviteLink: (link: CreatedInviteLink) => void

  onInvite: (peerId: number) =>
    Promise<string | null>

  onReply: (id: number, accept: boolean) =>
    Promise<string | null>
}


function FriendsPage({
  invitations,
  isTelegram,
  businessConfigured,
  inviteLink,
  onInviteLink,
  onInvite,
  onReply,
}: FriendsPageProps) {

  const [peerId, setPeerId] = useState('')
  const [notice, setNotice] = useState('')


  // Создание приглашения

  async function sendInvite() {

    const id = Number(peerId.trim())

    if (
      !/^\d+$/.test(peerId.trim()) ||
      !Number.isSafeInteger(id) ||
      id <= 0
    ) {
      setNotice('Введите корректный Telegram ID')
      return
    }

    const error = await onInvite(id)

    if (error) {
      setNotice(error)
      return
    }

    setNotice('Приглашение создано')
    setPeerId('')
  }


  // Принятие или отклонение

  async function replyInvite(
    id: number,
    accept: boolean
  ) {

    const error = await onReply(id, accept)

    setNotice(
      error ?? (
        accept
          ? 'Приглашение принято'
          : 'Приглашение отклонено'
      )
    )
  }


  const incoming = invitations.filter(
    item => item.direction === 'incoming'
  )

  const outgoing = invitations.filter(
    item => item.direction === 'outgoing'
  )


  return (
    <section className="friends-page">

      <h2>Друзья</h2>


      <InviteLinkShare
        isTelegram={isTelegram}
        businessConfigured={businessConfigured}
        link={inviteLink}
        onLink={onInviteLink}
      />

      {/* Запасной способ приглашения */}

      <div className="glass-panel">

        <h3>Пригласить по Telegram ID</h3>

        <input
          className="glass-input"
          placeholder="Telegram ID"
          aria-label="Telegram ID друга"
          inputMode="numeric"
          value={peerId}
          onChange={e => setPeerId(e.target.value)}
        />

        <button
          type="button"
          className="primary-button"
          onClick={() => void sendInvite()}
        >
          Отправить приглашение
        </button>

        {notice && (
          <p className="muted" role="status">
            {notice}
          </p>
        )}

      </div>


      {/* Входящие приглашения */}

      <h3>Входящие приглашения</h3>

      {incoming.length === 0 && (
        <p className="muted">
          Нет новых приглашений
        </p>
      )}

      {incoming.map(item => (

        <div
          className="glass-panel"
          key={item.id}
        >

          <strong>
            {item.peer_name ?? `Друг · ${item.peer_id}`}
          </strong>

          <p className="muted">
            Предлагает создать огонёк
          </p>

          <div className="invite-actions">

            <button
              type="button"
              className="accept-button"
              onClick={() => void replyInvite(item.id, true)}
            >
              Принять
            </button>

            <button
              type="button"
              className="decline-button"
              onClick={() => void replyInvite(item.id, false)}
            >
              Отклонить
            </button>

          </div>

        </div>

      ))}


      {/* Исходящие приглашения */}

      <h3>Исходящие приглашения</h3>

      {outgoing.length === 0 && (
        <p className="muted">
          Нет отправленных приглашений
        </p>
      )}

      {outgoing.map(item => (

        <div
          className="glass-panel"
          key={item.id}
        >

          <strong>
            {item.peer_name ?? `Друг · ${item.peer_id}`}
          </strong>

          <p className="muted">
            Ожидает подтверждения
          </p>

        </div>

      ))}

    </section>
  )
}

export default FriendsPage
