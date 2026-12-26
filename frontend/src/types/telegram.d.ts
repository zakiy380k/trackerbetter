interface TelegramWebApp {
  initData: string
  initDataUnsafe?: { start_param?: string }
  openTelegramLink?: (url: string) => void

  ready: () => void
  expand: () => void
  close: () => void

  setHeaderColor?: (color: string) => void
  setBackgroundColor?: (color: string) => void

  HapticFeedback?: {
    selectionChanged: () => void

    impactOccurred: (
      style: 'light' | 'medium' | 'heavy'
    ) => void

    notificationOccurred: (
      type: 'error' | 'success' | 'warning'
    ) => void
  }
}

interface Window {
  Telegram?: {
    WebApp: TelegramWebApp
  }
}
