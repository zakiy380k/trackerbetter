import {
  motion,
  AnimatePresence,
  useReducedMotion,
} from 'motion/react'

import type { ReactNode } from 'react'
import type { Tab } from './BottomNav'


interface PageTransitionProps {
  tab: Tab
  children: ReactNode
}


function PageTransition({
  tab,
  children,
}: PageTransitionProps) {

  const reduceMotion = useReducedMotion()

  return (
    <AnimatePresence
      mode="wait"
      initial={false}
    >

      <motion.div
        key={tab}
        className="page-transition"

        initial={{
          opacity: 0,
          y: reduceMotion ? 0 : 12,
          scale: reduceMotion ? 1 : 0.98,
        }}

        animate={{
          opacity: 1,
          y: 0,
          scale: 1,
        }}

        exit={{
          opacity: 0,
          y: reduceMotion ? 0 : -8,
        }}

        transition={{
          duration: reduceMotion ? 0 : 0.2,
          ease: 'easeOut',
        }}
      >
        {children}
      </motion.div>

    </AnimatePresence>
  )
}

export default PageTransition