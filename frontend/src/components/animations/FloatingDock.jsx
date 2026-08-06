import React, { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { cn } from '../../utils/cn';

const dockItems = [
  { name: 'Dashboard', icon: '📊', to: '/dashboard' },
  { name: 'Leads', icon: '🎯', to: '/leads' },
  { name: 'Campaigns', icon: '📧', to: '/campaigns' },
  { name: 'Discover', icon: '🔍', to: '/discover-leads' },
  { name: 'Deliverability', icon: '🛡️', to: '/deliverability' },
  { name: 'Settings', icon: '⚙️', to: '/settings' },
];

const FloatingDock = ({ items = dockItems, className }) => {
  const [hoveredIndex, setHoveredIndex] = useState(null);

  return (
    <div className={cn('relative flex flex-col h-full w-full max-w-xs gap-2 justify-end', className)}>
      <div className="relative flex flex-col gap-3 p-3 bg-black/50 backdrop-blur-sm border border-white/[0.08] rounded-2xl">
        {items.map((item, index) => (
          <div
            key={item.name}
            className="relative flex items-center justify-center"
            onMouseEnter={() => setHoveredIndex(index)}
            onMouseLeave={() => setHoveredIndex(null)}
          >
            <AnimatePresence>
              {hoveredIndex === index && (
                <motion.div
                  layoutId="hover-pill"
                  className="absolute inset-0 flex items-center justify-center"
                  initial={{ opacity: 0, scale: 0.8 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.8 }}
                  transition={{ duration: 0.2 }}
                >
                  <div className="h-10 w-10 rounded-full bg-amber-500/20 border border-amber-500/30 flex items-center justify-center">
                    <span className="text-sm">{item.icon}</span>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
            <motion.a
              href={item.to}
              whileHover={{ scale: 1.1 }}
              className={cn(
                'flex h-10 w-10 items-center justify-center rounded-full',
                hoveredIndex === index
                  ? 'bg-transparent text-amber-400'
                  : 'bg-white/[0.06] text-white/70 hover:bg-white/[0.08] hover:text-white'
              )}
            >
              <span className="text-base">{item.icon}</span>
            </motion.a>
          </div>
        ))}
      </div>
    </div>
  );
};

export default FloatingDock;
