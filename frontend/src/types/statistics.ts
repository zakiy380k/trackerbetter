export interface DailyStatistics {
  date: string
  sent: number
  received: number
}

export interface Statistics {
  enabled: boolean
  year: number

  sent: number
  received: number

  photos: number
  voice_messages: number
  voice_seconds: number

  active_days: number
  first_activity: string | null

  week: DailyStatistics[]
}