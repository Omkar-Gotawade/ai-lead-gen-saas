import React from 'react';
import { motion } from 'framer-motion';
import { ShieldCheck, Activity } from 'lucide-react';

export default function Footer() {
  return (
    <footer className="bg-surface-0 border-t border-border-subtle pt-20 pb-12">
      <div className="max-w-7xl mx-auto px-6">
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-8 mb-16">
          <div className="col-span-2 lg:col-span-2">
            <div className="flex items-center gap-2.5 mb-5">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-brand-600 to-brand-400 text-white flex items-center justify-center font-bold text-lg shadow-md shadow-brand-500/20">
                P
              </div>
              <span className="font-display font-bold text-xl text-ink-900 tracking-tight">Prosario</span>
            </div>
            <p className="text-ink-500 text-sm max-w-sm mb-6 leading-relaxed">
              The AI-powered outbound infrastructure for high-growth revenue teams. Automated lead discovery, warmup rotation, and guaranteed inbox placement.
            </p>

            {/* Live Status Badge */}
            <div className="inline-flex items-center gap-2.5 px-3 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/20 text-xs font-semibold text-emerald-600">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              <span>All Systems Operational · 99.4% Deliverability</span>
            </div>
          </div>
          
          <div>
            <h4 className="font-bold text-ink-900 text-sm mb-4">Product</h4>
            <ul className="flex flex-col gap-2.5 text-xs">
              <li><a href="#product" className="text-ink-500 hover:text-brand-600 transition-colors">AI Lead Discovery</a></li>
              <li><a href="#product" className="text-ink-500 hover:text-brand-600 transition-colors">Inbox Warmup Engine</a></li>
              <li><a href="#product" className="text-ink-500 hover:text-brand-600 transition-colors">DNS Sentinel</a></li>
              <li><a href="#solutions" className="text-ink-500 hover:text-brand-600 transition-colors">ROI Calculator</a></li>
              <li><a href="#pricing" className="text-ink-500 hover:text-brand-600 transition-colors">Pricing & Plans</a></li>
            </ul>
          </div>
          
          <div>
            <h4 className="font-bold text-ink-900 text-sm mb-4">Resources</h4>
            <ul className="flex flex-col gap-2.5 text-xs">
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">Deliverability Guide</a></li>
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">Cold Outreach Masterclass</a></li>
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">DNS Setup (SPF/DKIM/DMARC)</a></li>
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">API Documentation</a></li>
            </ul>
          </div>
          
          <div>
            <h4 className="font-bold text-ink-900 text-sm mb-4">Company</h4>
            <ul className="flex flex-col gap-2.5 text-xs">
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">About Us</a></li>
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">Customer Stories</a></li>
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">Privacy Policy</a></li>
              <li><a href="#" className="text-ink-500 hover:text-brand-600 transition-colors">Terms of Service</a></li>
            </ul>
          </div>
        </div>
        
        <div className="pt-8 border-t border-border-subtle flex flex-col md:flex-row items-center justify-between gap-4 text-xs text-ink-400">
          <p>© {new Date().getFullYear()} Prosario Technologies Inc. All rights reserved.</p>
          <div className="flex gap-6">
            <span className="text-ink-400">SOC-2 Type II Certified</span>
            <span className="text-ink-400">GDPR Compliant</span>
            <span className="text-ink-400">99.99% Uptime SLA</span>
          </div>
        </div>
      </div>
    </footer>
  );
}

