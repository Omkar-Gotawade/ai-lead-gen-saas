import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { ArrowRight, Star } from 'lucide-react';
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
    <section className="relative pt-32 pb-20 overflow-hidden bg-surface-0 min-h-[90vh] flex flex-col justify-center">
      {/* Stripe-style colorful mesh background */}
      <div className="absolute inset-0 bg-stripe-mesh opacity-20 pointer-events-none mix-blend-multiply" />
      <div className="absolute -top-1/2 -right-1/4 w-[1000px] h-[1000px] bg-brand-300/40 rounded-full blur-[100px] pointer-events-none mix-blend-multiply" />
      <div className="absolute -bottom-1/2 -left-1/4 w-[800px] h-[800px] bg-accent-400/20 rounded-full blur-[100px] pointer-events-none mix-blend-multiply" />
      
      <div className="max-w-7xl mx-auto px-6 relative z-10 w-full flex flex-col lg:flex-row items-center gap-16">
        
        {/* Text Content */}
        <div className="lg:w-[40%] text-center lg:text-left pt-10">
          <motion.div 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="flex items-center justify-center lg:justify-start gap-1 text-yellow-500 mb-6"
          >
            {[...Array(5)].map((_, i) => (
              <Star key={i} className="w-5 h-5 fill-current" />
            ))}
            <span className="text-ink-600 text-sm font-medium ml-2">5.0 on G2 Crowd</span>
          </motion.div>
          
          <motion.h1 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1 }}
            className="text-5xl md:text-7xl font-display font-bold text-ink-900 tracking-tight leading-[1.1] mb-6"
          >
            Outbound infrastructure <br className="hidden md:block"/>
            <span className="text-brand-500">for modern teams.</span>
          </motion.h1>
          
          <motion.p 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.2 }}
            className="text-xl text-ink-600 mb-10 max-w-2xl mx-auto lg:mx-0 leading-relaxed font-medium"
          >
            Scale your cold email volume without sacrificing deliverability. Prosario automates inbox warming, lead enrichment, and campaign execution.
          </motion.p>
          
          <motion.form 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.3 }}
            onSubmit={handleStart}
            className="flex flex-col sm:flex-row gap-3 max-w-md mx-auto lg:mx-0"
          >
            <input 
              type="email" 
              placeholder="Enter your work email" 
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="flex-1 bg-surface-0 border border-border-muted text-ink-900 rounded-lg px-4 py-3.5 focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-brand-500 transition-shadow shadow-sm placeholder:text-ink-400"
            />
            <button 
              type="submit"
              className="bg-brand-500 hover:bg-brand-600 text-white px-6 py-3.5 rounded-lg font-semibold flex items-center justify-center gap-2 transition-all shadow-sm hover:shadow-md hover:-translate-y-0.5"
            >
              Start Free
              <ArrowRight className="w-4 h-4" />
            </button>
          </motion.form>
          <motion.p 
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 0.4 }}
            className="text-sm text-ink-500 mt-4 text-center lg:text-left"
          >
            14-day free trial. No credit card required.
          </motion.p>
        </div>

        {/* Visual/Mockup */}
        <motion.div 
          initial={{ opacity: 0, x: 20 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: 0.3, duration: 0.8 }}
          className="lg:w-[60%] relative perspective-1000 hidden md:block lg:-mt-24"
        >
          <div className="relative w-[115%] max-w-none rounded-2xl border border-border-subtle bg-surface-0 shadow-2xl overflow-hidden transform rotate-y-[-6deg] rotate-x-[4deg] hover:rotate-y-[-2deg] hover:rotate-x-[2deg] hover:scale-[1.02] transition-all duration-1000 ease-out ml-4">
            {/* Fake UI Header */}
            <div className="h-12 border-b border-border-subtle bg-surface-1 flex items-center px-4 gap-2">
              <div className="flex gap-1.5">
                <div className="w-3 h-3 rounded-full bg-red-400"></div>
                <div className="w-3 h-3 rounded-full bg-yellow-400"></div>
                <div className="w-3 h-3 rounded-full bg-green-400"></div>
              </div>
              <div className="mx-auto w-1/3 h-5 bg-surface-3 rounded flex items-center justify-center">
                <div className="w-1/2 h-2 bg-ink-200 rounded-full"></div>
              </div>
            </div>
            
            {/* Dashboard Mockup Image */}
            <img 
              src={isDark ? "/dashboard-dark.png" : "/dashboard-light.png"} 
              alt="Prosario Dashboard Preview" 
              className="w-full h-auto block"
            />
          </div>
        </motion.div>
        
      </div>
    </section>
  );
}
