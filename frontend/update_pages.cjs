const fs = require('fs');
const path = require('path');

const landingPagePath = path.join(__dirname, 'src', 'pages', 'LandingPage.jsx');
let content = fs.readFileSync(landingPagePath, 'utf8');

// 1. Add imports
content = content.replace(
  "import { Link } from 'react-router-dom'",
  "import { Link } from 'react-router-dom'\nimport { AuroraBackground } from '../components/animations/AuroraBackground'\nimport { ShinyText } from '../components/animations/ShinyText'\nimport { SpotlightCard } from '../components/animations/SpotlightCard'"
);

// 2. Wrap Hero in AuroraBackground
content = content.replace(
  "{/* ── Hero ── */}",
  "{/* ── Hero ── */}\n      <AuroraBackground>"
);

content = content.replace(
  "      </section>\n\n      {/* ── Stats bar ── */}",
  "      </section>\n      </AuroraBackground>\n\n      {/* ── Stats bar ── */}"
);

// 3. ShinyText for the H1 span
content = content.replace(
  /<span style=\{\{ background: 'linear-gradient\(135deg, #fbbf24 0%, #f59e0b 40%, #06b6d4 100%\)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent', backgroundClip: 'text' \}\}>\s*that closes deals for you\s*<\/span>/,
  "<ShinyText shimmerWidth={200} className=\"inline-block\">\n              <span style={{ background: 'linear-gradient(135deg, #fbbf24 0%, #f59e0b 40%, #06b6d4 100%)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent', backgroundClip: 'text' }}>\n                that closes deals for you\n              </span>\n            </ShinyText>"
);

// 4. Feature cards to SpotlightCard
const featureOld = `<div key={title} style={{
              background: 'rgba(255,255,255,0.02)',
              border: '1px solid rgba(255,255,255,0.06)',
              borderRadius: 16, padding: '1.75rem',
              transition: 'background 0.2s, border-color 0.2s, transform 0.2s',
              cursor: 'default',
              position: 'relative',
              overflow: 'hidden',
            }}
              onMouseEnter={e => { e.currentTarget.style.background = bgColor; e.currentTarget.style.borderColor = borderColor; e.currentTarget.style.transform = 'translateY(-3px)'; }}
              onMouseLeave={e => { e.currentTarget.style.background = 'rgba(255,255,255,0.02)'; e.currentTarget.style.borderColor = 'rgba(255,255,255,0.06)'; e.currentTarget.style.transform = 'translateY(0)'; }}
            >`;

const featureNew = `<SpotlightCard key={title} spotlightColor="rgba(245,158,11,0.15)" style={{
              background: 'rgba(255,255,255,0.02)',
              borderRadius: 16, padding: '1.75rem',
              cursor: 'default',
            }} className="border-white/[0.06] transition-all duration-200">`;

content = content.replace(featureOld, featureNew);

// End of feature card
content = content.replace(
  /<\/div>\n          \)\)\}\n        <\/div>\n      <\/section>\n\n      \{\/\* ── Testimonials ── \*\/\}/,
  "</SpotlightCard>\n          ))}\n        </div>\n      </section>\n\n      {/* ── Testimonials ── */}"
);

// 5. Testimonial cards to SpotlightCard
const testOld = `<div key={name} style={{
                background: 'rgba(255,255,255,0.025)',
                border: '1px solid rgba(255,255,255,0.06)',
                borderRadius: 16, padding: '1.75rem',
                transition: 'border-color 0.2s',
              }}
                onMouseEnter={e => e.currentTarget.style.borderColor = 'rgba(245,158,11,0.2)'}
                onMouseLeave={e => e.currentTarget.style.borderColor = 'rgba(255,255,255,0.06)'}
              >`;

const testNew = `<SpotlightCard key={name} spotlightColor="rgba(6,182,212,0.15)" style={{
                background: 'rgba(255,255,255,0.025)',
                borderRadius: 16, padding: '1.75rem',
              }} className="border-white/[0.06]">`;

content = content.replace(testOld, testNew);

content = content.replace(
  /<\/div>\n            \)\)\}\n          <\/div>\n        <\/div>\n      <\/section>\n\n      \{\/\* ── Pricing ── \*\/\}/,
  "</SpotlightCard>\n            ))}\n          </div>\n        </div>\n      </section>\n\n      {/* ── Pricing ── */}"
);


fs.writeFileSync(landingPagePath, content);
console.log('LandingPage.jsx updated successfully.');

// NOW METRICS DASHBOARD
const metricsPath = path.join(__dirname, 'src', 'pages', 'MetricsDashboard.jsx');
let metricsContent = fs.readFileSync(metricsPath, 'utf8');

metricsContent = metricsContent.replace(
  "import { Card, CardHeader, CardTitle, CardContent } from '../components/ui/Card';",
  "import { Card, CardHeader, CardTitle, CardContent } from '../components/ui/Card';\nimport { SpotlightCard } from '../components/animations/SpotlightCard';\nimport { AnimatedList } from '../components/animations/AnimatedList';"
);

// MetricCard function update
const metricCardOld = `<Card>
      <CardContent>
        <div className="flex items-center justify-between mb-3">`;

const metricCardNew = `<SpotlightCard spotlightColor="rgba(255,255,255,0.1)" className="h-full bg-surface border-ink-100">
      <CardContent className="h-full">
        <div className="flex items-center justify-between mb-3">`;

metricsContent = metricsContent.replace(metricCardOld, metricCardNew);
metricsContent = metricsContent.replace(
  /<\/CardContent>\n    <\/Card>/,
  "</CardContent>\n    </SpotlightCard>"
);

// Wrap replied leads table in AnimatedList
metricsContent = metricsContent.replace(
  /<tbody>\n\s*\{repliedLeads.map\(\(lead\) => \(/,
  "<AnimatedList as=\"tbody\">\n                    {repliedLeads.map((lead) => ("
);
metricsContent = metricsContent.replace(
  /<\/tr>\n\s*\)\)\}\n\s*<\/tbody>/,
  "</tr>\n                    ))}\n                  </AnimatedList>"
);


fs.writeFileSync(metricsPath, metricsContent);
console.log('MetricsDashboard.jsx updated successfully.');
