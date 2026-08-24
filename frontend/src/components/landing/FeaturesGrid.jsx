import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { 
  Zap, 
  ShieldCheck, 
  Mail, 
  TrendingUp, 
  Search, 
  MessageSquare, 
  Sparkles, 
  CheckCircle2, 
  Sliders, 
  Flame, 
  Activity,
  ArrowRight,
  Send,
  RefreshCw,
  Lock
} from 'lucide-react';
import { useTheme } from '../../context/ThemeContext';

export default function FeaturesGrid() {
  const { isDark } = useTheme();
  
  // Interactive State for AI Prompt preview
  const [selectedPersona, setSelectedPersona] = useState('founder');
  const [warmupDay, setWarmupDay] = useState(14);
  const [copiedKey, setCopiedKey] = useState(null);

  const personas = {
    founder: {
      subject: "Quick question about {{company}}'s outbound pipeline",
      body: "Hi {{first_name}}, saw your recent Series A announcement on TechCrunch! Scaling outbound SDRs usually breaks deliverability. How are you maintaining 99%+ inbox placement as you double send volume?",
      metrics: "68% Open Rate · 24% Reply Rate"
    },
    vp_sales: {
      subject: "Automating 50+ warmed mailboxes for {{company}}",
      body: "Hey {{first_name}}, noticed your team is hiring 4 enterprise AEs. Instead of burning primary Google domains, we automatically rotate 50+ secondary inboxes with custom DKIM and ramp schedules.",
      metrics: "74% Open Rate · 31% Reply Rate"
    },
    agency: {
      subject: "White-label outbound infrastructure for client accounts",
      body: "Hi {{first_name}}, managing cold outreach across 15+ client brands gets messy. Prosario isolates domains, auto-warms inboxes, and provides client-facing deliverability health reports in one dashboard.",
      metrics: "82% Open Rate · 38% Reply Rate"
    }
  };

  return (
    <section className="py-28 bg-surface-1 relative overflow-hidden" id="product">
      {/* Background radial glow */}
      <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] bg-brand-500/5 rounded-full blur-[140px] pointer-events-none" />

      <div className="max-w-7xl mx-auto px-6 relative z-10">
        
        {/* Section Header */}
        <div className="text-center max-w-3xl mx-auto mb-20">
          <motion.div 
            initial={{ opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-brand-50 border border-brand-200/80 mb-5"
          >
            <Sparkles className="w-3.5 h-3.5 text-brand-600" />
            <span className="text-brand-800 text-xs font-semibold uppercase tracking-wider">Engineered for High-Volume Outbound</span>
          </motion.div>
          
          <motion.h2 
            initial={{ opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.1 }}
            className="font-display text-4xl md:text-5xl font-extrabold text-ink-900 tracking-tight mb-5"
          >
            A complete outbound OS. <br/>
            <span className="text-brand-500">Zero spam folder penalties.</span>
          </motion.h2>
          
          <motion.p 
            initial={{ opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.2 }}
            className="text-lg text-ink-600 leading-relaxed font-normal"
          >
            Stop duct-taping five disconnected tools. Prosario unifies high-intent lead scraping, automated mailbox warming, and AI personalization into one powerful engine.
          </motion.p>
        </div>

        {/* Bento Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          
          {/* Card 1: Interactive AI Copywriter (Large Bento - 7 Cols) */}
          <motion.div 
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="lg:col-span-7 glass-card rounded-3xl p-8 flex flex-col justify-between"
          >
            <div>
              <div className="flex items-center justify-between mb-6">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-brand-500/10 text-brand-600 flex items-center justify-center">
                    <Sparkles className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-display text-xl font-bold text-ink-900">AI Hyper-Personalization</h3>
                    <p className="text-xs text-ink-500">Generates hyper-relevant icebreakers in 200ms</p>
                  </div>
                </div>
                
                {/* Persona Switcher Pills */}
                <div className="flex items-center bg-surface-2 p-1 rounded-xl gap-1">
                  <button 
                    onClick={() => setSelectedPersona('founder')}
                    className={`px-3 py-1 text-xs font-semibold rounded-lg transition-all ${
                      selectedPersona === 'founder' ? 'bg-surface-0 text-brand-600 shadow-sm' : 'text-ink-500 hover:text-ink-800'
                    }`}
                  >
                    Founder
                  </button>
                  <button 
                    onClick={() => setSelectedPersona('vp_sales')}
                    className={`px-3 py-1 text-xs font-semibold rounded-lg transition-all ${
                      selectedPersona === 'vp_sales' ? 'bg-surface-0 text-brand-600 shadow-sm' : 'text-ink-500 hover:text-ink-800'
                    }`}
                  >
                    VP Sales
                  </button>
                  <button 
                    onClick={() => setSelectedPersona('agency')}
                    className={`px-3 py-1 text-xs font-semibold rounded-lg transition-all ${
                      selectedPersona === 'agency' ? 'bg-surface-0 text-brand-600 shadow-sm' : 'text-ink-500 hover:text-ink-800'
                    }`}
                  >
                    Agency
                  </button>
                </div>
              </div>

              {/* Interactive Email Sandbox */}
              <div className="bg-surface-0 rounded-2xl p-5 border border-border-subtle shadow-sm space-y-3 font-sans">
                <div className="flex items-center justify-between pb-3 border-b border-border-subtle text-xs">
                  <div className="flex items-center gap-2 text-ink-500">
                    <span className="font-semibold text-ink-700">Subject:</span>
                    <span className="text-brand-600 font-mono">{personas[selectedPersona].subject}</span>
                  </div>
                  <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-mono text-[10px] font-bold">
                    Spam Score: 0.1 / 10 (Safe)
                  </span>
                </div>
                
                <p className="text-sm text-ink-800 leading-relaxed font-normal">
                  {personas[selectedPersona].body}
                </p>
                
                <div className="pt-2 flex items-center justify-between text-xs text-ink-500 border-t border-border-subtle">
                  <span className="flex items-center gap-1 text-emerald-600 font-semibold text-[11px]">
                    <TrendingUp className="w-3.5 h-3.5" /> {personas[selectedPersona].metrics}
                  </span>
                  <span className="font-mono text-[11px] text-ink-400">Tokens: 64 · Latency: 180ms</span>
                </div>
              </div>
            </div>

            <div className="mt-6 pt-4 border-t border-border-subtle flex items-center justify-between text-xs text-ink-500">
              <span>Automatically injects prospect data from LinkedIn & Crunchbase</span>
              <span className="text-brand-600 font-semibold flex items-center gap-1 cursor-pointer hover:underline">
                Explore AI Prompts <ArrowRight className="w-3.5 h-3.5" />
              </span>
            </div>
          </motion.div>

          {/* Card 2: Interactive Warmup Engine (5 Cols) */}
          <motion.div 
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.1 }}
            className="lg:col-span-5 glass-card rounded-3xl p-8 flex flex-col justify-between"
          >
            <div>
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-xl bg-amber-500/10 text-amber-600 flex items-center justify-center">
                  <Flame className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-display text-xl font-bold text-ink-900">Gradual Inbox Warmup</h3>
                  <p className="text-xs text-ink-500">Simulates real human P2P email conversations</p>
                </div>
              </div>

              {/* Interactive Ramp-up Slider */}
              <div className="bg-surface-0 rounded-2xl p-5 border border-border-subtle shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-ink-700">Warmup Schedule Progress</span>
                  <span className="px-2.5 py-1 rounded-lg bg-amber-50 text-amber-700 font-mono text-xs font-bold">
                    Day {warmupDay} of 21
                  </span>
                </div>

                {/* Slider */}
                <input 
                  type="range" 
                  min="1" 
                  max="21" 
                  value={warmupDay}
                  onChange={(e) => setWarmupDay(Number(e.target.value))}
                  className="w-full accent-brand-500 h-2 bg-surface-3 rounded-lg cursor-pointer"
                />

                {/* Visual Send Limit Bar */}
                <div className="grid grid-cols-2 gap-3 pt-2">
                  <div className="p-3 rounded-xl bg-surface-1 border border-border-subtle">
                    <div className="text-[10px] text-ink-400 font-semibold uppercase">Daily Safe Send Limit</div>
                    <div className="text-lg font-mono font-bold text-ink-900">{Math.round((warmupDay / 21) * 60)} / 60 emails</div>
                  </div>
                  <div className="p-3 rounded-xl bg-surface-1 border border-border-subtle">
                    <div className="text-[10px] text-ink-400 font-semibold uppercase">Inbox Health Score</div>
                    <div className="text-lg font-mono font-bold text-emerald-600">{Math.min(99, 70 + Math.round((warmupDay / 21) * 29))}%</div>
                  </div>
                </div>
              </div>
            </div>

            <div className="mt-6 pt-4 border-t border-border-subtle flex items-center justify-between text-xs text-ink-500">
              <span>Ramps from 2 → 60 sends/day safely</span>
              <span className="text-emerald-600 font-semibold flex items-center gap-1">
                <ShieldCheck className="w-4 h-4" /> 0% Spam Rate
              </span>
            </div>
          </motion.div>

          {/* Card 3: DNS Sentinel (4 Cols) */}
          <motion.div 
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.2 }}
            className="lg:col-span-4 glass-card rounded-3xl p-8 flex flex-col justify-between"
          >
            <div>
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-600 flex items-center justify-center">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-display text-xl font-bold text-ink-900">DNS Sentinel</h3>
                  <p className="text-xs text-ink-500">24/7 SPF, DKIM & DMARC Auditing</p>
                </div>
              </div>

              {/* Interactive Status List */}
              <div className="space-y-2.5">
                {[
                  { record: 'SPF Record', status: 'v=spf1 include:_spf.google.com ~all', valid: true },
                  { record: 'DKIM Signature', status: '2048-bit RSA active & aligned', valid: true },
                  { record: 'DMARC Policy', status: 'v=DMARC1; p=reject; rua=mailto:...', valid: true },
                  { record: 'Custom Tracking Domain', status: 'track.outbound.yourdomain.com', valid: true },
                ].map((item, i) => (
                  <div key={i} className="flex items-center justify-between p-3 rounded-xl bg-surface-0 border border-border-subtle text-xs">
                    <div>
                      <div className="font-semibold text-ink-900">{item.record}</div>
                      <div className="text-[10px] text-ink-400 font-mono truncate max-w-[180px]">{item.status}</div>
                    </div>
                    <span className="w-5 h-5 rounded-full bg-emerald-500/10 text-emerald-600 flex items-center justify-center shrink-0">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-6 pt-4 border-t border-border-subtle text-xs text-ink-500 flex items-center justify-between">
              <span>Automatic hourly verification</span>
              <span className="text-emerald-600 font-semibold">All Pass</span>
            </div>
          </motion.div>

          {/* Card 4: Multi-Mailbox Auto-Rotation (4 Cols) */}
          <motion.div 
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.3 }}
            className="lg:col-span-4 glass-card rounded-3xl p-8 flex flex-col justify-between"
          >
            <div>
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-xl bg-blue-500/10 text-blue-600 flex items-center justify-center">
                  <RefreshCw className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-display text-xl font-bold text-ink-900">Mailbox Auto-Rotation</h3>
                  <p className="text-xs text-ink-500">Evenly distributes email volume</p>
                </div>
              </div>

              {/* Visual Multi-Mailbox Cluster */}
              <div className="space-y-2.5">
                {[
                  { email: 'alex@tryprosario.co', provider: 'Google', sends: '48/50', health: 99 },
                  { email: 'alex.s@prosariooutbound.io', provider: 'Microsoft', sends: '44/50', health: 98 },
                  { email: 'alex@reachprosario.com', provider: 'Custom SMTP', sends: '39/50', health: 100 },
                ].map((mb, i) => (
                  <div key={i} className="p-3 rounded-xl bg-surface-0 border border-border-subtle text-xs flex items-center justify-between">
                    <div>
                      <div className="font-mono font-medium text-ink-900">{mb.email}</div>
                      <div className="text-[10px] text-ink-400">{mb.provider} · {mb.sends} sent today</div>
                    </div>
                    <span className="px-2 py-0.5 rounded-md bg-brand-50 text-brand-700 font-mono text-[10px] font-bold">
                      {mb.health}%
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-6 pt-4 border-t border-border-subtle text-xs text-ink-500 flex items-center justify-between">
              <span>Distributes 10,000+ emails/day</span>
              <span className="text-brand-600 font-semibold">Load Balanced</span>
            </div>
          </motion.div>

          {/* Card 5: Real-time Funnel Analytics (4 Cols) */}
          <motion.div 
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.4 }}
            className="lg:col-span-4 glass-card rounded-3xl p-8 flex flex-col justify-between"
          >
            <div>
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-xl bg-purple-500/10 text-purple-600 flex items-center justify-center">
                  <TrendingUp className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-display text-xl font-bold text-ink-900">Funnel Intelligence</h3>
                  <p className="text-xs text-ink-500">Live conversion & reply tracking</p>
                </div>
              </div>

              {/* Conversion Waterfall */}
              <div className="space-y-3 bg-surface-0 p-4 rounded-2xl border border-border-subtle">
                <div>
                  <div className="flex justify-between text-xs font-semibold text-ink-700 mb-1">
                    <span>Delivered (99.2%)</span>
                    <span className="font-mono">4,960</span>
                  </div>
                  <div className="w-full bg-surface-2 rounded-full h-2 overflow-hidden">
                    <div className="bg-brand-500 h-full rounded-full w-[99%]" />
                  </div>
                </div>

                <div>
                  <div className="flex justify-between text-xs font-semibold text-ink-700 mb-1">
                    <span>Opened (68.4%)</span>
                    <span className="font-mono">3,392</span>
                  </div>
                  <div className="w-full bg-surface-2 rounded-full h-2 overflow-hidden">
                    <div className="bg-indigo-400 h-full rounded-full w-[68%]" />
                  </div>
                </div>

                <div>
                  <div className="flex justify-between text-xs font-semibold text-ink-700 mb-1">
                    <span>Positive Replies (28.6%)</span>
                    <span className="font-mono text-emerald-600 font-bold">970</span>
                  </div>
                  <div className="w-full bg-surface-2 rounded-full h-2 overflow-hidden">
                    <div className="bg-emerald-500 h-full rounded-full w-[28%]" />
                  </div>
                </div>
              </div>
            </div>

            <div className="mt-6 pt-4 border-t border-border-subtle text-xs text-ink-500 flex items-center justify-between">
              <span>Automatic sentiment classification</span>
              <span className="text-purple-600 font-semibold">Live Feed</span>
            </div>
          </motion.div>

        </div>
      </div>
    </section>
  );
}

