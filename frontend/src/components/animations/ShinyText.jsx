import React from 'react';
import { motion } from 'framer-motion';
import { cn } from '../../utils/cn';

export function ShinyText({ children, className, shimmerWidth = 200, color = 'rgba(245,158,11,0.5)' }) {
  return (
    <motion.span
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: 'easeOut' }}
      className={cn('relative inline-block', className)}
      style={{
        '--shimmer-color': color,
        '--shimmer-width': `${shimmerWidth}px`,
      }}
    >
      {children}
      <span className="absolute inset-0 pointer-events-none opacity-50 animate-shimmer-slide" />
    </motion.span>
  );
}
