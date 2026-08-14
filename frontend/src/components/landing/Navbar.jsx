import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Menu, X, Sun, Moon } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { useTheme } from '../../context/ThemeContext';

export default function Navbar() {
  const [scrolled, setScrolled] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const { isDark, toggleTheme } = useTheme();
  const navigate = useNavigate();

  useEffect(() => {
    const handleScroll = () => {
      setScrolled(window.scrollY > 20);
    };
    window.addEventListener('scroll', handleScroll);
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  return (
    <nav 
      className={`fixed top-0 left-0 right-0 z-50 transition-all duration-300 ${
        scrolled ? 'backdrop-blur-md shadow-sm border-b border-border-subtle' : 'border-b border-transparent'
      }`}
      style={{
        backgroundColor: scrolled ? (isDark ? 'rgba(15, 23, 42, 0.85)' : 'rgba(255, 255, 255, 0.85)') : 'transparent'
      }}
    >
      <div className="max-w-7xl mx-auto px-6 h-20 flex items-center justify-between">
        {/* Logo */}
        <Link to="/" className="flex items-center gap-2.5 group">
          <div className="w-9 h-9 rounded-xl bg-brand-500 text-white flex items-center justify-center font-bold text-xl shadow-sm transition-transform group-hover:scale-105">
            P
          </div>
          <span className="font-display font-bold text-xl text-ink-900 tracking-tight">Prosario</span>
        </Link>

        {/* Desktop Nav */}
        <div className="hidden md:flex items-center gap-8">
          <a href="#product" className="text-sm font-medium text-ink-600 hover:text-ink-900 transition-colors">Product</a>
          <a href="#solutions" className="text-sm font-medium text-ink-600 hover:text-ink-900 transition-colors">Solutions</a>
          <a href="#pricing" className="text-sm font-medium text-ink-600 hover:text-ink-900 transition-colors">Pricing</a>
          <div className="w-px h-5 bg-border-muted"></div>
          <button 
            onClick={toggleTheme} 
            className="w-9 h-9 flex items-center justify-center rounded-full text-ink-600 hover:bg-surface-2 transition-colors"
            title={isDark ? "Switch to Light Mode" : "Switch to Dark Mode"}
          >
            {isDark ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <button onClick={() => navigate('/login')} className="text-sm font-medium text-ink-600 hover:text-ink-900 transition-colors">Log in</button>
          <button 
            onClick={() => navigate('/login')} 
            className="text-sm font-semibold text-white bg-brand-500 hover:bg-brand-600 px-5 py-2.5 rounded-full shadow-sm hover:shadow-md transition-all"
          >
            Start Free Trial
          </button>
        </div>

        {/* Mobile menu toggle */}
        <button className="md:hidden text-ink-700" onClick={() => setMobileMenuOpen(!mobileMenuOpen)}>
          {mobileMenuOpen ? <X /> : <Menu />}
        </button>
      </div>
    </nav>
  );
}
