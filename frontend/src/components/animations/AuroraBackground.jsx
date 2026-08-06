import React, { useEffect, useRef } from 'react';
import { cn } from '../../utils/cn';

export function AuroraBackground({ children, className }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let time = 0;
    const colors = [
      [124, 58, 237], // purple-600
      [16, 185, 129], // emerald-500
      [245, 158, 11], // amber-500
    ];

    const resize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    
    window.addEventListener('resize', resize);
    resize();

    const draw = () => {
      time += 0.002;
      
      // We'll create a very soft, dark aurora effect
      ctx.fillStyle = '#0a0b0f'; // Base background matching our app
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      ctx.globalCompositeOperation = 'screen';
      
      for (let i = 0; i < 3; i++) {
        const x = Math.sin(time + i * 1.5) * (canvas.width * 0.4) + canvas.width / 2;
        const y = Math.cos(time * 0.8 + i) * (canvas.height * 0.3) + canvas.height / 2;
        const radius = canvas.width * 0.6;

        const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
        // Very low opacity to keep it subtle
        gradient.addColorStop(0, `rgba(${colors[i][0]}, ${colors[i][1]}, ${colors[i][2]}, 0.15)`);
        gradient.addColorStop(1, 'rgba(0, 0, 0, 0)');

        ctx.fillStyle = gradient;
        ctx.fillRect(0, 0, canvas.width, canvas.height);
      }
      
      ctx.globalCompositeOperation = 'source-over';
      requestAnimationFrame(draw);
    };

    draw();

    return () => window.removeEventListener('resize', resize);
  }, []);

  return (
    <div className={cn('relative w-full h-full bg-[#0a0b0f]', className)}>
      <canvas
        ref={canvasRef}
        className="absolute inset-0 z-0 pointer-events-none opacity-80"
        style={{ filter: 'blur(40px)' }}
      />
      <div className="relative z-10 w-full h-full">{children}</div>
    </div>
  );
}
