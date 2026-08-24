import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  ArrowRight, 
  CheckCircle2, 
  XCircle, 
  HelpCircle, 
  ChevronDown, 
  ChevronUp, 
  Sparkles,
  Zap
} from 'lucide-react';
import { Link } from 'react-router-dom';

import Navbar from '../components/landing/Navbar';
import HeroSection from '../components/landing/HeroSection';
import FeaturesGrid from '../components/landing/FeaturesGrid';
import Footer from '../components/landing/Footer';

export default function LandingPage() {
  const [openFaq, setOpenFaq] = useState(null);

  const faqs = [
    {
      q: "How does Prosario guarantee my emails won't go to spam?",
      a: "Prosario uses an automated warmup engine, DNS Sentinel auditing (SPF, DKIM, DMARC), and custom tracking domains. We evenly rotate sends across secondary inboxes with human-like sending intervals, keeping spam complaint rates below 0.05%."
    },
    {
      q: "Can I connect my existing Google Workspace or Outlook accounts?",
      a: "Yes! You can connect Google Workspace, Microsoft 365, or custom SMTP/IMAP inboxes with 1-click OAuth. Prosario automatically manages their send quotas and health scores."
    },
    {
      q: "How accurate is the AI Lead Discovery data?",
      a: "We perform real-time verification at the moment of search. Every email address undergoes SMTP handshake verification, MX validation, and catch-all detection, guaranteeing a 98%+ deliverability rate on enriched contacts."
    },
    {
      q: "Is there a free trial?",
      a: "Yes! We offer a 14-day full-access trial with 50 free enriched leads and 500 automated sends. No credit card is required to get started."
    }
  ];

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

        {/* ─── Comparison Matrix Table ───────────────────────────── */}
        <section className="py-24 bg-surface-1 relative overflow-hidden" id="comparison">
          <div className="max-w-6xl mx-auto px-6 relative z-10">
            <div className="text-center max-w-3xl mx-auto mb-16">
              <h2 className="font-display text-3xl md:text-4xl font-extrabold text-ink-900 tracking-tight mb-4">
                Why modern sales teams choose Prosario.
              </h2>
              <p className="text-base text-ink-600 font-normal">
                Compare Prosario against legacy cold email tools and manual SDR workflows.
              </p>
            </div>

            <div className="glass-card rounded-3xl overflow-hidden shadow-lg border border-border-subtle">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-border-subtle bg-surface-0/60">
                      <th className="py-5 px-6 font-bold text-ink-900 w-1/3">Capability</th>
                      <th className="py-5 px-6 font-bold text-brand-600 bg-brand-500/5 w-1/4">
                        <div className="flex items-center gap-2">
                          <span className="w-2 h-2 rounded-full bg-brand-500" />
                          <span>Prosario</span>
                        </div>
                      </th>
                      <th className="py-5 px-6 font-medium text-ink-500 w-1/5">Legacy Email Tools</th>
                      <th className="py-5 px-6 font-medium text-ink-500 w-1/5">Manual SDR Teams</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-subtle text-xs">
                    {[
                      { cap: "AI Real-time Lead Enrichment", pro: true, leg: false, man: "Slow (Hours)" },
                      { cap: "Automated Multi-Mailbox Warmup", pro: true, leg: "Requires 3rd-party ($99/mo)", man: false },
                      { cap: "DNS Sentinel 24/7 SPF/DKIM Watch", pro: true, leg: false, man: false },
                      { cap: "Live Spam Score Verification", pro: true, leg: "Basic keyword check", man: false },
                      { cap: "AI Hyper-Personalized Copywriting", pro: true, leg: "Generic templates", man: "Inconsistent" },
                      { cap: "Multi-domain Auto-Rotation", pro: true, leg: false, man: false },
                      { cap: "Setup Time", pro: "2 minutes", leg: "3 - 5 days", man: "2 - 4 weeks" }
                    ].map((row, idx) => (
                      <tr key={idx} className="hover:bg-surface-0/50 transition-colors">
                        <td className="py-4 px-6 font-semibold text-ink-800">{row.cap}</td>
                        <td className="py-4 px-6 font-bold text-brand-600 bg-brand-500/5">
                          {row.pro === true ? (
                            <div className="flex items-center gap-1.5 text-emerald-600">
                              <CheckCircle2 className="w-4 h-4 fill-emerald-100" /> Included
                            </div>
                          ) : (
                            <span>{row.pro}</span>
                          )}
                        </td>
                        <td className="py-4 px-6 text-ink-500">
                          {row.leg === false ? (
                            <XCircle className="w-4 h-4 text-ink-300" />
                          ) : (
                            <span>{row.leg}</span>
                          )}
                        </td>
                        <td className="py-4 px-6 text-ink-500">
                          {row.man === false ? (
                            <XCircle className="w-4 h-4 text-ink-300" />
                          ) : (
                            <span>{row.man}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </section>

        {/* ─── Frequently Asked Questions ────────────────────────── */}
        <section className="py-24 bg-surface-0 relative" id="faq">
          <div className="max-w-4xl mx-auto px-6 relative z-10">
            <div className="text-center mb-16">
              <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-brand-50 border border-brand-200/80 mb-4">
                <HelpCircle className="w-3.5 h-3.5 text-brand-600" />
                <span className="text-brand-800 text-xs font-semibold uppercase tracking-wider">Got Questions?</span>
              </div>
              <h2 className="font-display text-3xl md:text-4xl font-extrabold text-ink-900 tracking-tight">
                Frequently Asked Questions
              </h2>
            </div>

            <div className="space-y-4">
              {faqs.map((faq, idx) => (
                <div 
                  key={idx} 
                  className="glass-card rounded-2xl p-6 transition-all border border-border-subtle cursor-pointer select-none"
                  onClick={() => setOpenFaq(openFaq === idx ? null : idx)}
                >
                  <div className="flex items-center justify-between font-bold text-ink-900 text-base">
                    <span>{faq.q}</span>
                    <span className="w-8 h-8 rounded-full bg-surface-2 flex items-center justify-center text-ink-600 shrink-0 ml-4">
                      {openFaq === idx ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                    </span>
                  </div>
                  <AnimatePresence>
                    {openFaq === idx && (
                      <motion.p 
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: 'auto' }}
                        exit={{ opacity: 0, height: 0 }}
                        className="text-sm text-ink-600 mt-4 leading-relaxed font-normal pt-3 border-t border-border-subtle"
                      >
                        {faq.a}
                      </motion.p>
                    )}
                  </AnimatePresence>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── High-Conversion Bottom CTA ────────────────────────── */}
        <section className="py-28 relative bg-surface-1 overflow-hidden">
          <div className="absolute inset-0 bg-stripe-mesh opacity-15 pointer-events-none mix-blend-multiply" />
          <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[700px] h-[700px] bg-brand-500/10 rounded-full blur-[140px] pointer-events-none" />
          
          <div className="max-w-4xl mx-auto px-6 relative z-10 text-center">
            <motion.div 
              initial={{ opacity: 0, y: 16 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-brand-50 border border-brand-200 text-brand-700 font-semibold text-xs mb-8"
            >
              <Zap className="w-3.5 h-3.5 fill-current" />
              <span>Launch your first high-deliverability sequence in under 2 minutes</span>
            </motion.div>
            
            <motion.h2 
              initial={{ opacity: 0, y: 16 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: 0.1 }}
              className="font-display text-4xl md:text-6xl font-extrabold tracking-tight mb-6 text-ink-900 leading-[1.1]"
            >
              Ready to automate your <br/> outbound engine?
            </motion.h2>
            
            <motion.p 
              initial={{ opacity: 0, y: 16 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: 0.2 }}
              className="text-lg text-ink-600 mb-10 max-w-2xl mx-auto font-normal leading-relaxed"
            >
              Join 450+ high-growth B2B revenue teams who scaled cold outreach without ever landing in the spam folder.
            </motion.p>
            
            <motion.div 
              initial={{ opacity: 0, y: 16 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: 0.3 }}
              className="flex flex-col sm:flex-row items-center justify-center gap-4"
            >
              <Link 
                to="/signup" 
                className="btn-primary-glow w-full sm:w-auto flex items-center justify-center gap-2 bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white px-8 py-4 rounded-xl text-base font-bold transition-all shadow-lg shadow-brand-500/25"
              >
                <span>Start 14-Day Free Trial</span>
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link 
                to="/login" 
                className="w-full sm:w-auto px-8 py-4 rounded-xl text-base font-semibold text-ink-700 bg-surface-0 border border-border-muted hover:bg-surface-2 transition-all shadow-sm"
              >
                Sign In to Account
              </Link>
            </motion.div>

            <motion.div 
              initial={{ opacity: 0 }}
              whileInView={{ opacity: 1 }}
              viewport={{ once: true }}
              transition={{ delay: 0.4 }}
              className="mt-10 flex flex-wrap items-center justify-center gap-6 text-xs text-ink-500 font-medium"
            >
              <div className="flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-emerald-500" /> Cancel anytime</div>
              <div className="flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-emerald-500" /> No credit card required</div>
              <div className="flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-emerald-500" /> 24/7 Priority Deliverability Support</div>
            </motion.div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}

