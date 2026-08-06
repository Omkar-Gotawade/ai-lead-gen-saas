import React from 'react';
import { motion } from 'framer-motion';
import { cn } from '../../utils/cn';

export function FadeInWhenVisible({
  children,
  className,
  delay = 0,
  duration = 0.5,
  direction = 'up',
  distance = 16,
  once = true,
  ...props
}) {
  const directionMap = {
    up: { y: distance },
    down: { y: -distance },
    left: { x: distance },
    right: { x: -distance },
    none: {},
  };

  return (
    <motion.div
      initial={{ opacity: 0, ...(direction !== 'none' ? directionMap[direction] : {}) }}
      whileInView={{ opacity: 1, x: 0, y: 0 }}
      viewport={{ once }}
      transition={{ duration, delay, ease: [0.4, 0, 0.2, 1] }}
      className={cn(className)}
      {...props}
    >
      {children}
    </motion.div>
  );
}
