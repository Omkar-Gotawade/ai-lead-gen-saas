import React from 'react';
import { motion } from 'framer-motion';

const itemVariants = {
  hidden: { opacity: 0, y: 12 },
  show: (i) => ({
    opacity: 1,
    y: 0,
    transition: {
      type: 'spring',
      stiffness: 300,
      damping: 26,
      delay: i * 0.06,
    },
  }),
};

const containerVariants = (delayOffset) => ({
  hidden: { opacity: 0 },
  show: {
    opacity: 1,
    transition: { staggerChildren: delayOffset, delayChildren: 0.05 },
  },
});

export function AnimatedList({ children, className, delayOffset = 0.06, as = 'div', ...props }) {
  const MotionTag = motion[as] || motion.div;
  const childArray = React.Children.toArray(children).filter(
    (child) => child !== null && child !== undefined && child !== false
  );

  if (as === 'tbody') {
    return (
      <motion.tbody className={className} {...props}>
        {childArray.map((child, index) => (
          <motion.tr
            key={child.key || index}
            initial={{ opacity: 0, x: -10 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ type: 'spring', stiffness: 300, damping: 26, delay: index * delayOffset }}
          >
            {child.props.children}
          </motion.tr>
        ))}
      </motion.tbody>
    );
  }

  return (
    <MotionTag
      variants={containerVariants(delayOffset)}
      initial="hidden"
      animate="show"
      className={className}
      {...props}
    >
      {childArray.map((child, index) => (
        <motion.div
          key={child.key || index}
          variants={itemVariants}
          custom={index}
          className="contents"
        >
          {child}
        </motion.div>
      ))}
    </MotionTag>
  );
}
