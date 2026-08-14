import React from 'react';
import { motion } from 'framer-motion';

export default function Footer() {
  return (
    <footer className="bg-surface-0 border-t border-border-subtle pt-20 pb-10">
      <div className="max-w-7xl mx-auto px-6">
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-8 mb-16">
          <div className="col-span-2 lg:col-span-2">
            <div className="flex items-center gap-2.5 mb-6">
              <div className="w-8 h-8 rounded-lg bg-brand-500 text-white flex items-center justify-center font-bold text-lg">
                P
              </div>
              <span className="font-display font-bold text-xl text-ink-900 tracking-tight">Prosario</span>
            </div>
            <p className="text-ink-500 text-sm max-w-xs mb-8">
              The AI-powered outbound infrastructure for modern revenue teams. Build, automate, and scale your pipeline.
            </p>
          </div>
          
          <div>
            <h4 className="font-semibold text-ink-900 mb-4">Product</h4>
            <ul className="flex flex-col gap-3">
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Features</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Integrations</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Pricing</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Changelog</a></li>
            </ul>
          </div>
          
          <div>
            <h4 className="font-semibold text-ink-900 mb-4">Resources</h4>
            <ul className="flex flex-col gap-3">
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Documentation</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Blog</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Cold Email Guide</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">API Reference</a></li>
            </ul>
          </div>
          
          <div>
            <h4 className="font-semibold text-ink-900 mb-4">Company</h4>
            <ul className="flex flex-col gap-3">
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">About</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Customers</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Careers</a></li>
              <li><a href="#" className="text-sm text-ink-500 hover:text-ink-900 transition-colors">Contact</a></li>
            </ul>
          </div>
        </div>
        
        <div className="pt-8 border-t border-border-subtle flex flex-col md:flex-row items-center justify-between gap-4">
          <p className="text-sm text-ink-400">© 2026 Prosario Inc. All rights reserved.</p>
          <div className="flex gap-6">
            <a href="#" className="text-sm text-ink-400 hover:text-ink-900 transition-colors">Privacy Policy</a>
            <a href="#" className="text-sm text-ink-400 hover:text-ink-900 transition-colors">Terms of Service</a>
          </div>
        </div>
      </div>
    </footer>
  );
}
