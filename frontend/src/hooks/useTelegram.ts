import { useEffect } from 'react'

export function useTelegram() {
  const tg = window.Telegram?.WebApp

  const initData = tg?.initData ?? ''
  const isTelegram = Boolean(initData)

  useEffect(() => {
    if (!tg) return

    tg.ready()

    if (!tg.initData) return

    tg.expand()

    try {
      tg.setHeaderColor?.('#0c0d15')
      tg.setBackgroundColor?.('#0c0d15')
    } catch {
      // Для старых версий Telegram
    }
  }, [tg])


  function vibrate() {
    if (!isTelegram) return

    try {
      tg?.HapticFeedback?.selectionChanged()
    } catch {
      // Устройство может не поддерживать вибрацию
    }
  }


  function notify(
    type: 'error' | 'success' | 'warning'
  ) {
    if (!isTelegram) return

    try {
      tg?.HapticFeedback?.notificationOccurred(type)
    } catch {
      // Вибрация необязательна
    }
  }


  return {
    tg,
    initData,
    isTelegram,
    vibrate,
    notify,
  }
}