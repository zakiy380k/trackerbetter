import {
  useEffect,
  useState,
  useRef,
} from 'react'

import BottomNav from './components/BottomNav'
import PageTransition from './components/PageTransition'
import { IncomingInviteLink, getInviteToken, type CreatedInviteLink } from './components/InviteLinks'

import StreaksPage from './pages/StreaksPage'
import FriendsPage from './pages/FriendsPage'
import ProfilePage from './pages/ProfilePage'
import StatisticsPage from './pages/StatisticsPage'

import { useTelegram } from './hooks/useTelegram'
import { api } from './api/client'

import type { Tab } from './components/BottomNav'
import type { Streak } from './types/streak'
import type { Invitation } from './types/invitation'
import type { Statistics } from './types/statistics'

import type {
  UserProfile,
  SocialSettings,
  SettingKey,
} from './types/profile'


// ================== DEMO ==================

const demoStreaks: Streak[] = [
  {
    pair_id: 1,
    peer_id: 101,
    peer_name: 'Андрей',
    current_streak: 47,
    best_streak: 52,
    my_activity_today: true,
    peer_activity_today: true,
    today_completed: true,
    flame_visible: true,
  },
  {
    pair_id: 2,
    peer_id: 102,
    peer_name: 'Максим',
    current_streak: 14,
    best_streak: 21,
    my_activity_today: true,
    peer_activity_today: false,
    today_completed: false,
    flame_visible: true,
  },
  {
    pair_id: 3,
    peer_id: 103,
    peer_name: 'Артём',
    current_streak: 3,
    best_streak: 3,
    my_activity_today: false,
    peer_activity_today: true,
    today_completed: false,
    flame_visible: true,
  },
]


const demoInvitations: Invitation[] = [
  {
    id: 4,
    peer_id: 104,
    peer_name: 'Дима',
    direction: 'incoming',
    created_at: new Date().toISOString(),
  },
]


const demoUser: UserProfile = {
  id: 100,
  first_name: 'Даниил',
  last_name: null,
  username: 'demo',
  photo_url: null,
  business_configured: true,
}


const demoStatistics: Statistics = {
  enabled: true,
  year: 2026,

  sent: 13492,
  received: 11354,

  photos: 1247,
  voice_messages: 386,
  voice_seconds: 45300,

  active_days: 243,
  first_activity: '2026-01-01',

  week: [
    { date: '2026-12-20', sent: 42, received: 30 },
    { date: '2026-12-21', sent: 80, received: 45 },
    { date: '2026-12-22', sent: 25, received: 20 },
    { date: '2026-12-23', sent: 67, received: 32 },
    { date: '2026-12-24', sent: 88, received: 53 },
    { date: '2026-12-25', sent: 105, received: 65 },
    { date: '2026-12-26', sent: 75, received: 52 },
  ],
}


// ================== APP ==================

function App() {

  const {
    isTelegram: hasTelegramData,
    vibrate,
    notify,
  } = useTelegram()
  
  const isTelegram =
    hasTelegramData &&
    import.meta.env.VITE_SOCIAL_PREVIEW !== 'true'

  // ================== STATE ==================

  const [inviteToken, setInviteToken] = useState<string | null>(
    () => isTelegram ? getInviteToken() : null
  )

  const [inviteLink, setInviteLink] = useState<CreatedInviteLink | null>(null)

  const [activeTab, setActiveTab] =
    useState<Tab>(inviteToken !== null ? 'friends' : 'streaks')

  const [user, setUser] =
    useState<UserProfile | null>(
      isTelegram ? null : demoUser
    )

  const [streaks, setStreaks] =
    useState<Streak[]>(
      isTelegram ? [] : demoStreaks
    )

  const [invitations, setInvitations] =
    useState<Invitation[]>(
      isTelegram ? [] : demoInvitations
    )

  const [statistics, setStatistics] =
    useState<Statistics | null>(
      isTelegram ? null : demoStatistics
    )

  const [settings, setSettings] =
    useState<SocialSettings>({
      streaks_enabled: !isTelegram,
      analytics_enabled: false,
    })

  const [loading, setLoading] =
    useState(isTelegram)

  const [error, setError] =
    useState('')

  const [busy, setBusy] =
    useState(false)

  const [actionMessage, setActionMessage] =
    useState('')

  const busyRef = useRef(false)


  // ================== INITIAL LOAD ==================

  useEffect(() => {

    if (!isTelegram) return

    const controller = new AbortController()
    const signal = controller.signal

    async function loadData() {

      try {

        const [
          me,
          series,
          requests,
          preferences,
          stats,
        ] = await Promise.all([
          api.getMe(signal),
          api.getStreaks(signal),
          api.getInvitations(signal),
          api.getSettings(signal),
          api.getStatistics(signal),
        ])

        if (signal.aborted) return

        setUser(me)
        setStreaks(series)
        setInvitations(requests)
        setSettings(preferences)
        setStatistics(stats)

      } catch (err) {

        if (signal.aborted) return

        setError(
          err instanceof Error
            ? err.message
            : 'Ошибка подключения к серверу'
        )

      } finally {

        if (!signal.aborted) {
          setLoading(false)
        }

      }
    }

    void loadData()

    return () => controller.abort()

  }, [isTelegram])


  // ================== REFRESH DATA ==================

  async function refreshData() {

    const [
      me,
      series,
      requests,
      preferences,
      stats,
    ] = await Promise.all([
      api.getMe(),
      api.getStreaks(),
      api.getInvitations(),
      api.getSettings(),
      api.getStatistics(),
    ])

    setUser(me)
    setStreaks(series)
    setInvitations(requests)
    setSettings(preferences)
    setStatistics(stats)
  }


  // ================== MUTATIONS ==================

  async function runMutation(
    action: () => Promise<unknown>
  ): Promise<string | null> {

    if (busyRef.current) {
      return 'Дождись завершения предыдущего запроса'
    }

    busyRef.current = true

    setBusy(true)
    setActionMessage('')

    let completed = false

    try {

      await action()
      completed = true

      await refreshData()

      notify('success')

      return null

    } catch (err) {

      notify('error')

      if (completed) {

        const message =
          'Изменения сохранены, но данные не обновились. Перезагрузи приложение.'

        setError(message)

        return message
      }

      return err instanceof TypeError
        ? 'Нет ответа сервера. Обнови данные перед повтором.'
        : err instanceof Error
          ? err.message
          : 'Ошибка выполнения запроса'

    } finally {

      busyRef.current = false
      setBusy(false)

    }
  }


  // ================== NAVIGATION ==================

  function changeTab(tab: Tab) {

    if (tab === activeTab) return

    vibrate()
    setActionMessage('')
    setActiveTab(tab)
  }


  // ================== CREATE INVITATION ==================

  async function createInvitation(
    peerId: number
  ): Promise<string | null> {

    if (!settings.streaks_enabled) {
      return 'Сначала включи огоньки в настройках'
    }


    // Реальный режим

    if (isTelegram) {

      return runMutation(
        () => api.createInvitation(peerId)
      )

    }


    // Демонстрационный режим

    if (peerId === demoUser.id) {
      return 'Нельзя пригласить самого себя'
    }

    if (streaks.some(item => item.peer_id === peerId)) {
      return 'У вас уже есть общий огонёк'
    }

    if (invitations.some(item => item.peer_id === peerId)) {
      return 'Приглашение уже существует'
    }

    if (peerId !== 105) {
      return 'Пользователь не найден. Для демо введи 105.'
    }

    setInvitations(previous => [
      ...previous,
      {
        id: Date.now(),
        peer_id: peerId,
        peer_name: 'Илья',
        direction: 'outgoing',
        created_at: new Date().toISOString(),
      },
    ])

    notify('success')

    return null
  }


  // ================== INVITE LINK ==================

  async function redeemInviteLink(token: string): Promise<string | null> {
    if (!isTelegram) return 'Открой приложение через Telegram'

    const problem = await runMutation(async () => {
      await api.redeemInviteLink(token)
      setInviteToken(null)
      setActiveTab('friends')
    })

    if (!problem) {
      setActionMessage('Запрос отправлен. Друг должен подтвердить его во входящих приглашениях.')
    }

    return problem
  }


  // ================== REPLY INVITATION ==================

  async function replyInvitation(
    id: number,
    accept: boolean
  ): Promise<string | null> {

    if (accept && !settings.streaks_enabled) {
      return 'Сначала включи огоньки'
    }


    // Реальный режим

    if (isTelegram) {

      return runMutation(() =>
        accept
          ? api.acceptInvitation(id)
          : api.declineInvitation(id)
      )

    }


    // Демонстрационный режим

    const invitation = invitations.find(
      item =>
        item.id === id &&
        item.direction === 'incoming'
    )

    if (!invitation) {
      return 'Приглашение не найдено'
    }

    if (accept) {

      setStreaks(previous => [
        ...previous,
        {
          pair_id: invitation.id,
          peer_id: invitation.peer_id,
          peer_name: invitation.peer_name,
          current_streak: 0,
          best_streak: 0,
          my_activity_today: false,
          peer_activity_today: false,
          today_completed: false,
          flame_visible: false,
        },
      ])

    }

    setInvitations(previous =>
      previous.filter(item => item.id !== id)
    )

    notify('success')

    return null
  }


  // ================== SETTINGS ==================

  async function updateSetting(
    key: SettingKey,
    enabled: boolean
  ) {

    // Реальный режим

    if (isTelegram) {

      const error = await runMutation(
        () => api.updateSettings({
          [key]: enabled,
        })
      )

      setActionMessage(
        error ?? 'Настройки сохранены'
      )

      return
    }


    // Демонстрационный режим

    setSettings(previous => ({
      ...previous,
      [key]: enabled,
    }))

  }


  // ================== LOADING ==================

  if (loading) {

    return (
      <main className="app">

        <div className="loading-screen">

          <div className="loader" />

          <p>Загрузка TrackerBetter...</p>

        </div>

      </main>
    )

  }


  // ================== ERROR ==================

  if (error || !user || !statistics) {

    return (
      <main className="app">

        <div className="glass-panel">

          <h2>Не удалось загрузить приложение</h2>

          <p className="muted">
            {error || 'Данные недоступны'}
          </p>

          <button
            type="button"
            className="primary-button"
            onClick={() => window.location.reload()}
          >
            Повторить
          </button>

        </div>

      </main>
    )

  }


  // ================== INTERFACE ==================

  return (
    <main className="app">

      {/* Шапка */}

      <header>
        <h2>
          Tracker<span>Better</span>
        </h2>
      </header>


      {/* Демо-режим */}

      {!isTelegram && (
        <p className="demo-note">
          Демонстрационный режим
        </p>
      )}


      {/* Индикатор сохранения */}

      {busy && (
        <p className="muted" role="status">
          Сохранение...
        </p>
      )}


      {/* Результат действия */}

      {actionMessage && (
        <p className="muted" role="status">
          {actionMessage}
        </p>
      )}


      {isTelegram && inviteToken !== null && (
        <IncomingInviteLink
          token={inviteToken}
          streaksEnabled={settings.streaks_enabled}
          businessConfigured={user.business_configured}
          busy={busy}
          onSettings={() => changeTab('profile')}
          onClose={() => setInviteToken(null)}
          onRedeem={redeemInviteLink}
        />
      )}

      <PageTransition tab={activeTab}>

        {/* Огоньки */}

        {activeTab === 'streaks' &&
          settings.streaks_enabled && (

            <StreaksPage
              streaks={streaks}
            />

        )}


        {/* Друзья */}

        {activeTab === 'friends' &&
          settings.streaks_enabled && (

            <fieldset
              className="read-only-panel"
              disabled={busy}
            >

              <FriendsPage
                invitations={invitations}
                isTelegram={isTelegram}
                businessConfigured={user.business_configured}
                inviteLink={inviteLink}
                onInviteLink={setInviteLink}
                onInvite={createInvitation}
                onReply={replyInvitation}
              />

            </fieldset>

        )}


        {/* Огоньки отключены */}

        {(activeTab === 'streaks' ||
          activeTab === 'friends') &&
          !settings.streaks_enabled && (

            <div className="glass-panel">

              <h3>Огоньки отключены</h3>

              <p className="muted">
                Включи огоньки в настройках,
                чтобы создавать серии с друзьями.
              </p>

              <button
                type="button"
                className="primary-button"
                onClick={() => changeTab('profile')}
              >
                Открыть настройки
              </button>

            </div>

        )}


        {/* Статистика */}

        {activeTab === 'statistics' && (

          settings.analytics_enabled ? (

            <StatisticsPage
              statistics={statistics}
            />

          ) : (

            <div className="glass-panel">

              <h3>Статистика отключена</h3>

              <p className="muted">
                Разреши сбор статистики
                для будущих итогов года.
              </p>

              <button
                type="button"
                className="primary-button"
                onClick={() => changeTab('profile')}
              >
                Открыть настройки
              </button>

            </div>

          )

        )}


        {/* Профиль */}

        {activeTab === 'profile' && (

          <fieldset
            className="read-only-panel"
            disabled={busy}
          >

            <ProfilePage
              user={user}
              settings={settings}
              onChange={(key, enabled) =>
                void updateSetting(key, enabled)
              }
            />

          </fieldset>

        )}

      </PageTransition>


      {/* Нижняя навигация */}

      <BottomNav
        activeTab={activeTab}
        onChange={changeTab}
      />

    </main>
  )
}

export default App
