import React from 'react';
import { motion } from 'framer-motion';
import { cn } from '../../utils/cn';

export function BackgroundGradient({
  children,
  className,
  gradientOpacity = 0.15,
  animate = true,
  ...props
}) {
  const gradientStyle = {
    '--gradient-opacity': gradientOpacity,
  };

  return (
    <motion.div
      initial={animate ? { opacity: 0, y: 10 } : { opacity: 1 }}
      animate={animate ? { opacity: 1, y: 0 } : undefined}
      transition={animate ? { duration: 0.4, ease: [0.4, 0, 0.2, 1] } : undefined}
      className={cn(
        'relative group cursor-pointer rounded-[calc(var(--radius-card)+4px)] overflow-hidden p-px',
        'before:absolute before:inset-0 before-z-[-1] before:bg-surface',
        'before:rounded-[calc(var(--radius-card)+4px)] before:transition-opacity before:duration-500',
        className
      )}
      style={gradientStyle}
      {...props}
    >
      <motion.div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-px left-0 right-0 top-0 opacity-0 shadow-[0px_2px_12px_rgba(15,14,23,0.5)] group-hover:opacity-100 transition-opacity duration-500"
      />
      <motion.div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-2 left-0 right-0 top-0 z-0 opacity-0 group-hover:opacity-100 transition-opacity duration-500"
      >
        <div
          className="absolute top-0 left-0 w-full h-full"
          style={{
            background: `conic-gradient(
              from 0deg at 50% 50%,
              theme(colors.amber.500) var(--gradient-opacity),
              theme(colors.cyan.500) var(--gradient-opacity),
              theme(colors.purple.500) var(--gradient-opacity),
              theme(colors.amber.500) var(--gradient-opacity)
            )`,
            animation: 'rotate 3s linear infinite',
          }}
        />
        <div
          className="absolute -inset-[1px] rounded-[calc(var(--radius-card)+3px)] bg-surface"
        />
      </motion.div>
      <div className="relative h-full w-full border border-border-muted rounded-[var(--radius-card)] bg-surface">
        {children}
      </div>
    </motion.div>
  );
}
