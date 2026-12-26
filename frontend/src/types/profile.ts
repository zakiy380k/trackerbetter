export interface UserProfile {
  id: number
  first_name: string
  last_name: string | null
  username: string | null
  photo_url: string | null
  business_configured: boolean
}

export interface SocialSettings {
  streaks_enabled: boolean
  analytics_enabled: boolean
}

export type SettingKey = keyof SocialSettings