import React, { useState } from 'react'
import { Check, X, Sparkles, Zap, ChevronDown, ShieldCheck, ArrowRight, HelpCircle } from 'lucide-react'
import Button from '../components/ui/Button'
import { useToast } from '../context/ToastContext'

// FBIL reference rate published by RBI on 4 December 2026.
const rupeesPerDollar = 93.0431
const rupeeFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
})

function formatRupees(dollars) {
  return rupeeFormatter.format(dollars * rupeesPerDollar)
}

export default function Pricing() {
  const toast = useToast()
  const [isAnnual, setIsAnnual] = useState(true)
  const [openFaq, setOpenFaq] = useState(null)

  const handlePlanSelect = (plan) => {
    if (plan.current) return
    if (plan.name === 'Scale') {
      toast.info('For Scale plan inquiries, contact your Prosario onboarding lead or check Workspace Settings.')
      return
    }
    toast.info(`Self-serve billing for ${plan.name} opens after alpha. Early-access accounts automatically keep ALPHA30.`)
  }

  const plans = [
    {
      name: 'Starter',
      annualMonthlyUsd: 39,
      monthlyUsd: 49,
      description: 'Essential outbound infrastructure for early-stage teams & solo founders.',
      features: [
        { name: '500 verified emails / month', included: true },
        { name: '1 sending mailbox connection', included: true },
        { name: 'AI Hyper-Personalized copywriter', included: true },
        { name: 'Automated 21-day inbox warmup', included: true },
        { name: 'DNS Sentinel (SPF/DKIM audit)', included: true },
        { name: 'Real-time SMTP lead verification', included: true },
        { name: 'Multi-user team workspace', included: false },
        { name: 'Dedicated deliverability engineer', included: false },
      ],
      cta: 'Current Plan',
      current: true,
    },
    {
      name: 'Growth',
      annualMonthlyUsd: 119,
      monthlyUsd: 149,
      description: 'High-volume engine for scaling sales teams and fast-growing startups.',
      badge: 'MOST POPULAR',
      popular: true,
      features: [
        { name: '3,000 verified emails / month', included: true },
        { name: '5 multi-domain mailboxes with auto-rotation', included: true },
        { name: 'AI Hyper-Personalized copywriter', included: true },
        { name: 'Automated 21-day inbox warmup', included: true },
        { name: 'DNS Sentinel 24/7 SPF/DKIM watch', included: true },
        { name: 'Real-time SMTP lead verification', included: true },
        { name: 'Multi-user team workspace (3 seats)', included: true },
        { name: 'Priority inbox placement monitoring', included: true },
      ],
      cta: 'Upgrade to Growth',
    },
    {
      name: 'Enterprise / Scale',
      annualMonthlyUsd: 399,
      monthlyUsd: 499,
      description: 'Dedicated infrastructure for agencies and enterprise revenue orgs.',
      badge: 'UNLIMITED POWER',
      features: [
        { name: '15,000+ verified emails / month', included: true },
        { name: 'Unlimited sending mailboxes & domains', included: true },
        { name: 'AI Hyper-Personalized copywriter', included: true },
        { name: 'White-glove DNS & domain setup', included: true },
        { name: 'Custom tracking domain with SSL', included: true },
        { name: 'Unlimited team seats & client portals', included: true },
        { name: 'Dedicated Deliverability Architect', included: true },
        { name: 'Custom CRM Webhook & REST API access', included: true },
      ],
      cta: 'Contact Sales',
    },
  ]

  const faqs = [
    {
      q: 'How does mailbox auto-rotation protect my domain reputation?',
      a: 'Instead of sending 200 emails from a single address, Prosario distributes your campaign evenly across 5 to 50 inboxes (e.g. 30 sends/day each). This mimics natural human behavior and keeps spam scores near zero.',
    },
    {
      q: 'What is the alpha tester discount?',
      a: 'All alpha accounts locked into our early adopter program receive an automatic lifetime 30% discount on all plans once public billing opens.',
    },
    {
      q: 'Can I cancel or change plans anytime?',
      a: 'Yes, absolutely. You can upgrade, downgrade, or cancel at any time with zero long-term lock-in or cancellation penalties.',
    },
  ]

  return (
    <div className="p-6 md:p-10 space-y-12 max-w-6xl mx-auto">

      {/* Header */}
      <div className="text-center max-w-3xl mx-auto space-y-4">
        <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-brand-50 border border-brand-200 text-xs font-bold text-brand-700">
          <Sparkles className="w-3.5 h-3.5" />
          <span>Predictable, Transparent Pricing</span>
        </div>

        <h1 className="text-4xl md:text-5xl font-display font-extrabold text-ink-900 tracking-tight">
          Invest in deliverability. <br />
          <span className="text-brand-500">Scale your revenue.</span>
        </h1>

        <p className="text-base text-ink-500 font-normal">
          Every plan includes our automated warmup engine, DNS Sentinel monitoring, and real-time email verification.
        </p>

        {/* Monthly / Annual Billing Toggle */}
        <div className="flex items-center justify-center gap-3 pt-4">
          <span className={`text-xs font-bold ${!isAnnual ? 'text-ink-900' : 'text-ink-400'}`}>
            Monthly
          </span>
          <button
            type="button"
            onClick={() => setIsAnnual(!isAnnual)}
            className="w-12 h-6 rounded-full bg-brand-500 p-1 relative transition-colors focus:outline-none"
            aria-label="Toggle annual billing"
            aria-pressed={isAnnual}
          >
            <div
              className={`w-4 h-4 rounded-full bg-white transition-transform ${isAnnual ? 'translate-x-6' : 'translate-x-0'
                }`}
            />
          </button>
          <div className="flex items-center gap-1.5">
            <span className={`text-xs font-bold ${isAnnual ? 'text-ink-900' : 'text-ink-400'}`}>
              Annual
            </span>
            <span className="px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-600 font-bold text-[10px] uppercase tracking-wider">
              Save 20%
            </span>
          </div>
        </div>
        <p className="text-xs text-ink-500">Estimated INR prices using the 4 Dec 2026 reference rate of ₹93.0431 per US dollar.</p>
      </div>

      {/* Pricing Cards Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 items-stretch">
        {plans.map((plan, idx) => (
          <div
            key={idx}
            className={`glass-card rounded-3xl p-8 flex flex-col justify-between relative transition-all duration-300 ${plan.popular
                ? 'border-brand-500/40 shadow-2xl lg:-translate-y-2 ring-2 ring-brand-500/20'
                : 'border-border-subtle'
              }`}
          >
            {/* Popular Glow / Badge */}
            {plan.badge && (
              <div className="absolute -top-3.5 left-1/2 -translate-x-1/2">
                <span className="inline-block px-3.5 py-1 text-[10px] font-extrabold uppercase tracking-wider rounded-full bg-brand-500 text-white shadow-md">
                  {plan.badge}
                </span>
              </div>
            )}

            <div>
              <div className="mb-6">
                <h2 className="text-xl font-display font-bold text-ink-900">{plan.name}</h2>
                <p className="text-xs text-ink-500 mt-1.5 leading-relaxed">{plan.description}</p>
              </div>

              <div className="mb-6 pb-6 border-b border-border-subtle">
                <div className="flex flex-wrap items-baseline gap-1">
                  <span className="font-display text-4xl xl:text-5xl font-extrabold text-ink-900 tracking-tight">
                    {formatRupees(isAnnual ? plan.annualMonthlyUsd : plan.monthlyUsd)}
                  </span>
                  <span className="text-sm font-medium text-ink-400">/month</span>
                </div>
                <div className="text-[11px] text-ink-400 font-medium mt-1">
                  {isAnnual ? `Billed annually (${formatRupees(plan.annualMonthlyUsd * 12)}/yr)` : 'Billed monthly'}
                </div>
              </div>

              {/* Features list */}
              <ul className="space-y-3 mb-8 text-xs">
                {plan.features.map((feat, fIdx) => (
                  <li key={fIdx} className="flex items-start gap-2.5">
                    {feat.included ? (
                      <div className="w-4 h-4 rounded-full bg-emerald-500/10 text-emerald-600 flex items-center justify-center shrink-0 mt-0.5">
                        <Check className="w-3 h-3 stroke-[2.5]" />
                      </div>
                    ) : (
                      <div className="w-4 h-4 rounded-full bg-surface-2 text-ink-300 flex items-center justify-center shrink-0 mt-0.5">
                        <X className="w-3 h-3" />
                      </div>
                    )}
                    <span className={feat.included ? 'text-ink-800 font-medium' : 'text-ink-400'}>
                      {feat.name}
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            <div>
              <button
                type="button"
                disabled={plan.current}
                onClick={() => handlePlanSelect(plan)}
                className={`w-full py-3.5 rounded-xl font-bold text-xs flex items-center justify-center gap-2 transition-all ${plan.popular
                    ? 'btn-primary-glow bg-brand-500 hover:bg-brand-600 text-white active:scale-[0.98]'
                    : plan.current
                      ? 'bg-surface-2 text-ink-700 opacity-75 cursor-default'
                      : 'border border-border-muted hover:bg-surface-2 text-ink-900'
                  }`}
              >
                <span>{plan.cta}</span>
                {!plan.current && <ArrowRight className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Alpha Tester Guarantee */}
      <div className="glass-card rounded-3xl p-6 md:p-8 bg-gradient-to-r from-brand-500/10 via-surface-0 to-surface-0 border border-brand-500/20 max-w-4xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-6">
        <div className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-2xl bg-brand-500 text-white flex items-center justify-center shrink-0 shadow-md">
            <Zap className="w-6 h-6 fill-current" />
          </div>
          <div>
            <h3 className="text-base font-bold text-ink-900">Alpha Tester Lifetime Benefit</h3>
            <p className="text-xs text-ink-500 mt-0.5 leading-relaxed">
              All early-access users receive a guaranteed lifetime 30% discount on any paid plan upon public launch.
            </p>
          </div>
        </div>
        <span className="px-3.5 py-1.5 rounded-xl bg-surface-0 border border-brand-200 text-brand-700 font-mono text-xs font-bold whitespace-nowrap shadow-sm">
          CODE: ALPHA30
        </span>
      </div>

      {/* FAQs */}
      <div className="max-w-3xl mx-auto space-y-4 pt-4">
        <div className="text-center mb-6">
          <h2 className="text-xl font-display font-bold text-ink-900">Pricing FAQs</h2>
        </div>
        {faqs.map((faq, i) => (
          <div
            key={i}
            className="glass-card rounded-2xl border border-border-subtle"
          >
            <button
              type="button"
              aria-expanded={openFaq === i}
              className="w-full p-5 text-left flex items-center justify-between text-sm font-bold text-ink-900"
              onClick={() => setOpenFaq(openFaq === i ? null : i)}
            >
              <span>{faq.q}</span>
              <ChevronDown
                className={`w-4 h-4 text-ink-400 transition-transform ${openFaq === i ? 'rotate-180 text-brand-600' : ''
                  }`}
              />
            </button>
            {openFaq === i && (
              <p className="px-5 pb-5 text-xs text-ink-500 pt-3 border-t border-border-subtle leading-relaxed font-normal">
                {faq.a}
              </p>
            )}
          </div>
        ))}
      </div>

    </div>
  )
}

