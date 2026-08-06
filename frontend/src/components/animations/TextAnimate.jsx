import React, { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { cn } from '../../utils/cn';

const variants = {
  hide: { width: 0, opacity: 0 },
  visible: {
    width: 'auto',
    opacity: 1,
    transition: {
      width: { duration: 0.3 },
      opacity: { duration: 0.3 },
    },
  },
};

const itemVariants = {
  hidden: { opacity: 0, y: 10 },
  visible: {
    opacity: 1,
    y: 0,
    transition: { type: 'spring', stiffness: 300, damping: 24 },
  },
};

export function TextAnimate({
  children,
  className,
  delay = 0,
  duration = 0.05,
  stagger = 0.03,
  by = 'word',
  animation = 'slideUp',
}) {
  const words = children.split(' ');
  const [isDone, setIsDone] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setIsDone(true), 200);
    return () => clearTimeout(timer);
  }, []);

  const getVariant = (name) => {
    const animations = {
      slideUp: itemVariants.visible,
      slideDown: { opacity: 1, y: 0, transition: { type: 'spring', stiffness: 300, damping: 24 } },
      slideLeft: { opacity: 1, x: 0, transition: { type: 'spring', stiffness: 300, damping: 24 } },
      slideRight: { opacity: 1, x: 0, transition: { type: 'spring', stiffness: 300, damping: 24 } },
    };
    return animations[name] || itemVariants.visible;
  };

  const itemVariant = {
    hidden: animation === 'slideUp' ? { opacity: 0, y: 10 } :
            animation === 'slideDown' ? { opacity: 0, y: -10 } :
            animation === 'slideLeft' ? { opacity: 0, x: 10 } :
            animation === 'slideRight' ? { opacity: 0, x: -10 } :
            itemVariants.hidden,
    visible: {
      opacity: 1,
      y: animation === 'slideUp' ? 0 : animation === 'slideDown' ? 0 : undefined,
      x: animation === 'slideLeft' || animation === 'slideRight' ? 0 : undefined,
      transition: { type: 'spring', stiffness: 300, damping: 24, delay: delay + (by === 'word' ? stagger : 0) },
    },
  };

  const container = {
    hidden: {},
    visible: {
      transition: {
        staggerChildren: by === 'word' ? stagger : 0,
        delayChildren: delay,
      },
    },
  };

  return (
    <motion.span
      variants={container}
      initial="hidden"
      animate="visible"
      className={cn('inline-flex flex-wrap', className)}
    >
      {words.map((word, i) => (
        <motion.span
          key={i}
          variants={itemVariant}
          style={{
            display: 'inline-block',
            marginRight: i < words.length - 1 ? '0.25em' : '0',
          }}
        >
          {word}
          {i < words.length - 1 && ' '}
        </motion.span>
      ))}
    </motion.span>
  );
}
