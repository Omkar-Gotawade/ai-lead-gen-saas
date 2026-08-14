import React from 'react';
import { motion } from 'framer-motion';
import { Zap, Shield, Mail, TrendingUp, Search, MessageSquare } from 'lucide-react';

const features = [
  {
    icon: <Search className="w-6 h-6" />,
    title: "AI Lead Discovery",
    desc: "Our engine scans millions of data points to find your exact ICP, enriching leads with real-time verified data."
  },
  {
    icon: <MessageSquare className="w-6 h-6" />,
    title: "Hyper-Personalization",
    desc: "Generate unique, highly relevant email copy for every prospect based on their company news and LinkedIn activity."
  },
  {
    icon: <Shield className="w-6 h-6" />,
    title: "Deliverability Armor",
    desc: "Automated inbox rotation, sender reputation monitoring, and AI-driven warmups keep you out of the spam folder."
  },
  {
    icon: <Zap className="w-6 h-6" />,
    title: "Automated Sequences",
    desc: "Build complex multi-step drip campaigns that pause automatically when a prospect replies."
  },
  {
    icon: <Mail className="w-6 h-6" />,
    title: "Unified Inbox",
    desc: "Manage replies across hundreds of connected mailboxes from one single, intuitive interface."
  },
  {
    icon: <TrendingUp className="w-6 h-6" />,
    title: "Advanced Analytics",
    desc: "Track opens, clicks, and replies in real-time. A/B test subject lines and optimize your outbound engine."
  }
];

export default function FeaturesGrid() {
  return (
    <section className="py-32 bg-ink-50 relative" id="product">
      <div className="max-w-7xl mx-auto px-6">
        <div className="text-center mb-20">
          <h2 className="font-display text-3xl md:text-5xl font-bold text-ink-900 mb-4 tracking-tight">Everything you need to scale</h2>
          <p className="text-lg text-ink-600 max-w-2xl mx-auto">Stop paying for five different tools. Prosario combines lead generation, email sending, and CRM into one seamless platform.</p>
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
          {features.map((feature, idx) => (
            <motion.div 
              key={idx}
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: idx * 0.1 }}
              className="bg-white border border-ink-200 rounded-2xl p-8 hover:shadow-card-md transition-shadow group"
            >
              <div className="w-12 h-12 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center mb-6 group-hover:scale-110 transition-transform">
                {feature.icon}
              </div>
              <h3 className="text-xl font-bold text-ink-900 mb-3">{feature.title}</h3>
              <p className="text-ink-600 leading-relaxed">
                {feature.desc}
              </p>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  );
}
