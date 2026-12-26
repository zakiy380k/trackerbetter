export interface Invitation {
  id: number
  peer_id: number
  peer_name?: string
  direction: 'incoming' | 'outgoing'
  created_at: string
}