import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { ArrowRight, Star, ShieldCheck, Zap, Sparkles } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useTheme } from '../../context/ThemeContext';

export default function HeroSection() {
  const [email, setEmail] = useState('');
  const navigate = useNavigate();
  const { isDark } = useTheme();

  const handleStart = (e) => {
    e.preventDefault();
    if (email) {
      navigate('/signup', { state: { email } });
    } else {
      navigate('/signup');
    }
  };

  return (
    <section className="relative pt-32 pb-24 overflow-hidden bg-surface-0 min-h-[92vh] flex flex-col justify-center">
      {/* Ambient background glows */}
      <div className="absolute inset-0 bg-stripe-mesh opacity-20 pointer-events-none mix-blend-multiply" />
      <div className="absolute -top-1/4 -right-1/4 w-[850px] h-[850px] bg-brand-400/25 rounded-full blur-[140px] pointer-events-none" />
      <div className="absolute -bottom-1/4 -left-1/4 w-[750px] h-[750px] bg-accent-400/15 rounded-full blur-[140px] pointer-events-none" />
      
      <div className="max-w-7xl mx-auto px-6 relative z-10 w-full flex flex-col lg:flex-row items-center gap-16">
        
        {/* Text Content */}
        <div className="lg:w-[42%] text-center lg:text-left pt-6">
          <motion.div 
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-brand-50 border border-brand-200/80 mb-6 shadow-sm"
          >
            <div className="flex items-center gap-0.5 text-amber-400">
              {[...Array(5)].map((_, i) => (
                <Star key={i} className="w-3.5 h-3.5 fill-current" />
              ))}
            </div>
            <span className="text-brand-800 text-xs font-semibold tracking-wide">Rated 5.0 by 450+ Sales Teams</span>
          </motion.div>
          
          <motion.h1 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1 }}
            className="text-5xl md:text-6xl lg:text-7xl font-display font-extrabold text-ink-900 tracking-tight leading-[1.08] mb-6"
          >
            Outbound infrastructure <br className="hidden md:block"/>
            <span className="bg-gradient-to-r from-brand-500 via-brand-600 to-indigo-500 bg-clip-text text-transparent">
              for modern teams.
            </span>
          </motion.h1>
          
          <motion.p 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.2 }}
            className="text-lg md:text-xl text-ink-600 mb-8 max-w-xl mx-auto lg:mx-0 leading-relaxed font-normal"
          >
            Scale cold email volume without landing in spam. Prosario unifies AI lead discovery, automated inbox warmup, and high-conversion drip sequences.
          </motion.p>
          
          <motion.form 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.3 }}
            onSubmit={handleStart}
            className="flex flex-col sm:flex-row gap-3 max-w-md mx-auto lg:mx-0 mb-4"
          >
            <input 
              type="email" 
              placeholder="Enter your work email" 
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="flex-1 bg-surface-0 border border-border-muted text-ink-900 rounded-xl px-4 py-3.5 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-brand-500 transition-all shadow-sm placeholder:text-ink-400"
            />
            <button 
              type="submit"
              className="btn-primary-glow bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white px-6 py-3.5 rounded-xl font-semibold text-sm flex items-center justify-center gap-2 transition-all shadow-md"
            >
              <span>Start Free Trial</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </motion.form>
          
          <motion.div 
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 0.4 }}
            className="flex items-center justify-center lg:justify-start gap-4 text-xs text-ink-500 font-medium"
          >
            <span className="flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4 text-emerald-500" /> 14-day free trial
            </span>
            <span className="w-1 h-1 rounded-full bg-ink-300" />
            <span>No credit card required</span>
            <span className="w-1 h-1 rounded-full bg-ink-300" />
            <span>2-min setup</span>
          </motion.div>
        </div>

        {/* Visual/Mockup with Floating Badges */}
        <motion.div 
          initial={{ opacity: 0, x: 24 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: 0.3, duration: 0.8 }}
          className="lg:w-[58%] relative perspective-1000 hidden md:block lg:-mt-16"
        >
          {/* Ambient Glow behind image */}
          <div className="absolute inset-0 -m-6 bg-gradient-to-tr from-brand-500/20 to-accent-400/20 rounded-3xl blur-2xl pointer-events-none transform -rotate-1" />

          {/* Floating Pill: Top Right */}
          <motion.div 
            initial={{ opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: [0, -6, 0] }}
            transition={{ duration: 4, repeat: Infinity, ease: 'easeInOut' }}
            className="absolute -top-4 -right-4 z-20 glass-card px-3.5 py-2 rounded-xl flex items-center gap-2.5 shadow-xl border border-white/20"
          >
            <div className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-ping" />
            <div className="w-2.5 h-2.5 rounded-full bg-emerald-500 absolute" />
            <div className="text-left">
              <div className="text-[11px] font-bold text-ink-900 leading-tight">99.4% Inbox Placement</div>
              <div className="text-[10px] text-ink-500 font-medium">SPF, DKIM, DMARC Verified</div>
            </div>
          </motion.div>

          {/* Floating Pill: Bottom Left */}
          <motion.div 
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: [0, 6, 0] }}
            transition={{ duration: 4.5, repeat: Infinity, ease: 'easeInOut', delay: 0.5 }}
            className="absolute -bottom-5 -left-4 z-20 glass-card px-3.5 py-2.5 rounded-xl flex items-center gap-2.5 shadow-xl border border-white/20"
          >
            <div className="w-7 h-7 rounded-lg bg-brand-500/10 text-brand-600 flex items-center justify-center">
              <Zap className="w-4 h-4 fill-current" />
            </div>
            <div className="text-left">
              <div className="text-[11px] font-bold text-ink-900 leading-tight">1,240 Leads Enriched</div>
              <div className="text-[10px] text-emerald-600 font-semibold">+18.4% reply rate</div>
            </div>
          </motion.div>

          {/* Window Container */}
          <div className="relative w-[112%] max-w-none rounded-2xl border border-border-subtle bg-surface-0 shadow-2xl overflow-hidden transform rotate-y-[-6deg] rotate-x-[4deg] hover:rotate-y-[-2deg] hover:rotate-x-[2deg] hover:scale-[1.015] transition-all duration-1000 ease-out">
            {/* Fake UI Header */}
            <div className="h-11 border-b border-border-subtle bg-surface-1/90 backdrop-blur flex items-center px-4 gap-2">
              <div className="flex gap-1.5">
                <div className="w-3 h-3 rounded-full bg-red-400/90 shadow-inner"></div>
                <div className="w-3 h-3 rounded-full bg-yellow-400/90 shadow-inner"></div>
                <div className="w-3 h-3 rounded-full bg-green-400/90 shadow-inner"></div>
              </div>
              <div className="mx-auto w-1/3 h-5 bg-surface-3/60 rounded-md flex items-center justify-center">
                <div className="w-1/2 h-1.5 bg-ink-300 rounded-full"></div>
              </div>
              <div className="w-12"></div>
            </div>
            
            {/* Dashboard Mockup Image */}
            <img 
              src={isDark ? "/dashboard-dark.png" : "/dashboard-light.png"} 
              alt="Prosario Dashboard Preview" 
              className="w-full h-auto block select-none"
            />
          </div>
        </motion.div>
        
      </div>
    </section>
  );
}

