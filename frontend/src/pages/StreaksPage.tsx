import { useState } from 'react'

import Flame from "../components/Flame"
import StreakCard from "../components/StreakCard"
import StreakDetails from "../components/StreakDetails"

import type { Streak } from '../types/streak'

interface StreaksPageProps {
  streaks: Streak[]
}

function StreaksPage({ streaks }: StreaksPageProps) {
  const [selectedId, setSelectedId] =
    useState<number | null>(null)

  const selected = streaks.find(
    item => item.pair_id === selectedId
  )

  if (selected) {
    return (
      <StreakDetails
        streak={selected}
        onBack={() => setSelectedId(null)}
      />
    )
  }

  const current = Math.max(
    0,
    ...streaks.map(s => s.current_streak)
  )

  const record = Math.max(
    0,
    ...streaks.map(s => s.best_streak)
  )

  return (
    <>
      <section className="streak-card">
        <p>Твоя лучшая серия</p>

        <Flame days={current} size={120} />

        <h1>{current} дн.</h1>

        <p>Рекорд: {record} дн.</p>
      </section>

      <section className="streak-list">
        <h2>Мои огоньки</h2>

        <p className="demo-note">Демо-данные</p>

        {streaks.map(item => (
          <StreakCard
            key={item.pair_id}
            streak={item}
            onOpen={() => setSelectedId(item.pair_id)}
          />
        ))}
      </section>
    </>
  )
}

export default StreaksPage