const fs = require('fs');
const path = require('path');

// 1. Update Button.jsx to use motion.button
const buttonPath = path.join(__dirname, 'src', 'components', 'ui', 'Button.jsx');
let buttonContent = fs.readFileSync(buttonPath, 'utf8');

if (!buttonContent.includes('framer-motion')) {
  buttonContent = buttonContent.replace(
    "import React from 'react';",
    "import React from 'react';\nimport { motion } from 'framer-motion';"
  );
  buttonContent = buttonContent.replace(
    /<button/g,
    "<motion.button whileHover={{ scale: 1.01 }} whileTap={{ scale: 0.98 }}"
  );
  buttonContent = buttonContent.replace(
    /<\/button>/g,
    "</motion.button>"
  );
  fs.writeFileSync(buttonPath, buttonContent);
  console.log('Button.jsx updated');
}

// 2. Update AnimatedList to support tables
const animatedListPath = path.join(__dirname, 'src', 'components', 'animations', 'AnimatedList.jsx');
let alContent = fs.readFileSync(animatedListPath, 'utf8');

const newAlContent = `import React from 'react';
import { motion } from 'framer-motion';

export function AnimatedList({ children, className, delayOffset = 0.05, as = 'div', ...props }) {
  const container = {
    hidden: { opacity: 0 },
    show: {
      opacity: 1,
      transition: {
        staggerChildren: delayOffset,
      },
    },
  };

  const item = {
    hidden: { opacity: 0, y: 15 },
    show: { opacity: 1, y: 0, transition: { type: 'spring', stiffness: 300, damping: 24 } },
  };

  const Component = motion[as] || motion.div;
  const ItemComponent = as === 'tbody' ? motion.tr : motion.div;

  return (
    <Component
      variants={container}
      initial="hidden"
      animate="show"
      className={className}
      {...props}
    >
      {React.Children.map(children, (child, index) => {
        // If it's a tbody, the child is likely a tr, so we wrap in motion.tr
        return (
          <ItemComponent key={index} variants={item}>
            {as === 'tbody' ? child.props.children : child}
          </ItemComponent>
        );
      })}
    </Component>
  );
}`;
fs.writeFileSync(animatedListPath, newAlContent);
console.log('AnimatedList.jsx updated');

// 3. Update Campaigns.jsx
const campaignsPath = path.join(__dirname, 'src', 'pages', 'Campaigns.jsx');
let campaignsContent = fs.readFileSync(campaignsPath, 'utf8');

if (!campaignsContent.includes('AnimatedList')) {
  campaignsContent = campaignsContent.replace(
    "import { Sparkles, PenTool } from 'lucide-react';",
    "import { Sparkles, PenTool } from 'lucide-react';\nimport { AnimatedList } from '../components/animations/AnimatedList';"
  );
  campaignsContent = campaignsContent.replace(
    /<tbody>\n\s*\{campaigns.map\(\(campaign\) => \(/,
    "<AnimatedList as=\"tbody\">\n                {campaigns.map((campaign) => ("
  );
  campaignsContent = campaignsContent.replace(
    /<\/tr>\n\s*\)\)\}\n\s*<\/tbody>/,
    "</tr>\n                ))}\n              </AnimatedList>"
  );
  fs.writeFileSync(campaignsPath, campaignsContent);
  console.log('Campaigns.jsx updated');
}

// 4. Update DiscoverLeadsPage.jsx
const discoverPath = path.join(__dirname, 'src', 'pages', 'DiscoverLeadsPage.jsx');
let discoverContent = fs.readFileSync(discoverPath, 'utf8');

if (!discoverContent.includes('AnimatedList')) {
  discoverContent = discoverContent.replace(
    "import { Card, CardHeader, CardTitle, CardContent } from '../components/ui/Card';",
    "import { Card, CardHeader, CardTitle, CardContent } from '../components/ui/Card';\nimport { AnimatedList } from '../components/animations/AnimatedList';"
  );
  discoverContent = discoverContent.replace(
    /<tbody>\n\s*\{leads.map\(\(lead\) => \(/,
    "<AnimatedList as=\"tbody\">\n                    {leads.map((lead) => ("
  );
  discoverContent = discoverContent.replace(
    /<\/tr>\n\s*\)\)\}\n\s*<\/tbody>/,
    "</tr>\n                    ))}\n                  </AnimatedList>"
  );
  fs.writeFileSync(discoverPath, discoverContent);
  console.log('DiscoverLeadsPage.jsx updated');
}

