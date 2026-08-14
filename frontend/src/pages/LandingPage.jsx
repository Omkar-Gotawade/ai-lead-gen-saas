import React, { useEffect } from 'react';
import { motion } from 'framer-motion';
import { ArrowRight, CheckCircle2 } from 'lucide-react';
import { Link } from 'react-router-dom';

import Navbar from '../components/landing/Navbar';
import HeroSection from '../components/landing/HeroSection';
import FeaturesGrid from '../components/landing/FeaturesGrid';
import Footer from '../components/landing/Footer';

export default function LandingPage() {
  
  // Quick fix for smooth scrolling
  useEffect(() => {
    document.documentElement.style.scrollBehavior = 'smooth';
    return () => {
      document.documentElement.style.scrollBehavior = 'auto';
    };
  }, []);

  return (
    <div className="min-h-screen bg-surface-0 font-sans selection:bg-brand-500/30 selection:text-brand-800">
      <Navbar />
      
      <main>
        <HeroSection />
        
        <FeaturesGrid />

        {/* CTA Section */}
        <section className="py-32 relative bg-surface-0 overflow-hidden">
          {/* Subtle mesh background for CTA */}
          <div className="absolute inset-0 bg-stripe-mesh opacity-10 pointer-events-none mix-blend-multiply" />
          
          <div className="max-w-4xl mx-auto px-6 relative z-10 text-center">
            <motion.div 
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-brand-50 border border-brand-200 text-brand-600 font-semibold text-sm mb-8"
            >
              Start growing today
            </motion.div>
            
            <motion.h2 
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: 0.1 }}
              className="font-display text-4xl md:text-6xl font-bold tracking-tight mb-6 text-ink-900"
            >
              Ready to automate your <br/> outbound engine?
            </motion.h2>
            
            <motion.p 
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: 0.2 }}
              className="text-lg text-ink-600 mb-10 max-w-2xl mx-auto"
            >
              Join hundreds of B2B sales teams who have abandoned manual prospecting for Prosario's AI-driven infrastructure.
            </motion.p>
            
            <motion.div 
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: 0.3 }}
              className="flex flex-col sm:flex-row items-center justify-center gap-4"
            >
              <Link to="/login" className="w-full sm:w-auto flex items-center justify-center gap-2 bg-brand-500 hover:bg-brand-600 text-white px-8 py-4 rounded-xl text-lg font-semibold transition-all shadow-sm hover:-translate-y-1 hover:shadow-md">
                Start 14-Day Free Trial
                <ArrowRight className="w-5 h-5" />
              </Link>
              <Link to="/login" className="w-full sm:w-auto px-8 py-4 rounded-xl text-lg font-medium text-ink-700 bg-surface-0 border border-border-muted hover:bg-surface-1 transition-colors">
                Contact Sales
              </Link>
            </motion.div>

            <motion.div 
              initial={{ opacity: 0 }}
              whileInView={{ opacity: 1 }}
              viewport={{ once: true }}
              transition={{ delay: 0.5 }}
              className="mt-10 flex flex-wrap items-center justify-center gap-6 text-sm text-ink-500"
            >
              <div className="flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-brand-500" /> Cancel anytime</div>
              <div className="flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-brand-500" /> No credit card required</div>
              <div className="flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-brand-500" /> 24/7 Priority Support</div>
            </motion.div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
