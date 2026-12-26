export interface Invitation {
  id: number
  peer_id: number
  peer_name?: string
  direction: 'incoming' | 'outgoing'
  created_at: string
}

export interface InviteLink {
  url: string
  expires_in: number
}

export interface InviteLinkPreview {
  first_name: string | null
  last_name: string | null
  username: string | null
  expires_at: string
}
