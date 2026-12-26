export interface Streak {
  pair_id: number
  peer_id: number
  peer_name?: string

  current_streak: number
  best_streak: number

  my_activity_today: boolean
  peer_activity_today: boolean

  today_completed: boolean
  flame_visible: boolean
}