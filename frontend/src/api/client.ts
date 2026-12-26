import type { Streak } from '../types/streak'
import type { Invitation, InviteLink, InviteLinkPreview } from '../types/invitation'
import type { Statistics } from '../types/statistics'

import type {
  UserProfile,
  SocialSettings,
} from '../types/profile'


const errorMessages: Record<string, string> = {
  invite_link_unavailable: 'Ссылка уже использована или срок её действия истёк',
  too_many_invite_links: 'Слишком много ссылок. Попробуй позже.',
  telegram_unavailable: 'Telegram временно недоступен. Попробуй позже.',
  bot_username_unavailable: 'Не удалось получить имя бота',
  self_invite: 'Нельзя пригласить самого себя',
  user_not_found: 'Друг не зарегистрирован в TrackerBetter',
  business_not_connected: 'Обоим нужно подключить Business',
  streaks_disabled: 'Оба участника должны включить огоньки',
  already_pending: 'Приглашение уже существует',
  already_active: 'У вас уже есть общий огонёк',
  pair_exists: 'Такая пара уже существует',
  invalid_invitation: 'Приглашение больше недоступно',
  business_check_failed: 'Не удалось проверить Business',
  'Social API disabled': 'Огоньки временно недоступны',
  'Social beta unavailable': 'Бета-версия пока недоступна для твоего аккаунта',
  'Registration required': 'Сначала зарегистрируйся в TrackerBetter',
}


async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {

  const initData = window.Telegram?.WebApp.initData

  if (!initData) {
    throw new Error('Открой приложение через Telegram')
  }

  const headers = new Headers(options.headers)

  headers.set('Authorization', `tma ${initData}`)

  if (options.body) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`/api/social${path}`, {
    ...options,
    headers,
    cache: 'no-store',
    redirect: 'error',
  })

  if (response.status === 401) {
    throw new Error(
      'Ошибка авторизации. Открой Mini App заново.'
    )
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null)

    const detail =
      typeof data?.detail === 'string'
        ? data.detail
        : ''

    throw new Error(
      errorMessages[detail] ??
      (response.status === 403
        ? 'Сначала зарегистрируйся в TrackerBetter'
        : 'Не удалось выполнить запрос. Обнови данные перед повтором.')
    )
  }

  return response.json() as Promise<T>
}


export const api = {

  // Получение данных

  getMe: (signal?: AbortSignal) =>
    request<UserProfile>('/me', { signal }),

  getStreaks: (signal?: AbortSignal) =>
    request<Streak[]>('/streaks', { signal }),

  getInvitations: (signal?: AbortSignal) =>
    request<Invitation[]>('/invitations', { signal }),

  getSettings: (signal?: AbortSignal) =>
    request<SocialSettings>('/settings', { signal }),

  getStatistics: (signal?: AbortSignal) =>
    request<Statistics>('/statistics', { signal }),


  // Создание приглашения

  createInvitation: (peerId: number) =>
    request<{ status: string; pair_id: number }>(
      '/invitations',
      {
        method: 'POST',
        body: JSON.stringify({
          peer_id: peerId,
        }),
      }
    ),


  // Одноразовые приглашения по ссылке

  createInviteLink: () =>
    request<InviteLink>('/invite-links', {
      method: 'POST',
    }),

  previewInviteLink: (token: string, signal?: AbortSignal) =>
    request<InviteLinkPreview>('/invite-links/preview', {
      method: 'POST',
      body: JSON.stringify({ token }),
      signal,
    }),

  redeemInviteLink: (token: string) =>
    request<{ status: string; pair_id: number }>('/invite-links/redeem', {
      method: 'POST',
      body: JSON.stringify({ token }),
    }),


  // Принятие приглашения

  acceptInvitation: (id: number) =>
    request<{ status: string }>(
      `/invitations/${id}/accept`,
      {
        method: 'POST',
      }
    ),


  // Отклонение приглашения

  declineInvitation: (id: number) =>
    request<{ status: string }>(
      `/invitations/${id}/decline`,
      {
        method: 'POST',
      }
    ),


  // Изменение настроек

  updateSettings: (settings: Partial<SocialSettings>) =>
    request<{ status: string }>(
      '/settings',
      {
        method: 'PATCH',
        body: JSON.stringify(settings),
      }
    ),
}
