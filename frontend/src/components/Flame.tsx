interface FlameProps {
  days: number
  size?: number
}

function getFlameTier(days: number) {
  if (days >= 365) return 'legendary'
  if (days >= 100) return 'magic'
  if (days >= 30) return 'ice'
  if (days >= 7) return 'fire'
  if (days >= 3) return 'spark'

  return 'locked'
}

function Flame({ days, size = 110 }: FlameProps) {
  if (days < 3) {
    return (
      <div className="flame-locked">
        До огонька: {3 - days} дн.
      </div>
    )
  }

  const tier = getFlameTier(days)

  return (
    <div
      className="flame-art"
      data-tier={tier}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <div className="flame-outer" />
      <div className="flame-inner" />
      <div className="flame-particle" />
    </div>
  )
}

export default Flame