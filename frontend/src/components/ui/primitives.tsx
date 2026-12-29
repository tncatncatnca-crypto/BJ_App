import React from 'react';
import { cn } from '../../lib/utils';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'default' | 'primary' | 'danger' | 'ghost' | 'outline' | 'amber';
  size?: 'xs' | 'sm' | 'md' | 'lg';
}

export const Button: React.FC<ButtonProps> = ({
  className,
  variant = 'default',
  size = 'md',
  ...props
}) => {
  const variants: Record<string, string> = {
    default: 'bg-stealth-elevated hover:bg-[#1e2736] text-stealth-text border border-stealth-border',
    primary: 'bg-emerald-700/90 hover:bg-emerald-600 text-emerald-50 border border-emerald-500/40',
    danger: 'bg-rose-900/70 hover:bg-rose-800 text-rose-100 border border-rose-500/40',
    amber: 'bg-amber-800/70 hover:bg-amber-700 text-amber-100 border border-amber-500/40',
    ghost: 'bg-transparent hover:bg-stealth-elevated text-stealth-muted hover:text-stealth-text border border-transparent',
    outline: 'bg-transparent hover:bg-stealth-elevated text-stealth-text border border-stealth-border',
  };
  const sizes: Record<string, string> = {
    xs: 'px-2 py-1 text-xs rounded',
    sm: 'px-2.5 py-1.5 text-xs rounded-md',
    md: 'px-3.5 py-2 text-sm rounded-md',
    lg: 'px-5 py-2.5 text-sm font-semibold rounded-md',
  };
  return (
    <button
      className={cn(
        'inline-flex items-center justify-center gap-1.5 font-medium transition-colors disabled:opacity-40 disabled:pointer-events-none select-none',
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    />
  );
};

export const Card: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div
    className={cn('rounded-lg border border-stealth-border bg-stealth-panel shadow-sm', className)}
    {...props}
  />
);

export const Badge: React.FC<
  React.HTMLAttributes<HTMLSpanElement> & { tone?: 'neutral' | 'positive' | 'negative' | 'warn' | 'info' }
> = ({ className, tone = 'neutral', ...props }) => {
  const tones = {
    neutral: 'bg-stealth-elevated text-stealth-muted border-stealth-border',
    positive: 'bg-emerald-950/90 text-emerald-300 border-emerald-700/60',
    negative: 'bg-rose-950/90 text-rose-300 border-rose-700/60',
    warn: 'bg-amber-950/90 text-amber-300 border-amber-700/60',
    info: 'bg-sky-950/90 text-sky-300 border-sky-700/60',
  };
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 px-2 py-0.5 text-xs font-mono font-medium rounded border',
        tones[tone],
        className
      )}
      {...props}
    />
  );
};

export const Input: React.FC<React.InputHTMLAttributes<HTMLInputElement>> = ({ className, ...props }) => (
  <input
    className={cn(
      'w-full rounded-md border border-stealth-border bg-stealth-bg px-2.5 py-1.5 text-sm text-stealth-text placeholder:text-stealth-muted/60 focus:outline-none focus:border-emerald-600/70',
      className
    )}
    {...props}
  />
);

export const Select: React.FC<React.SelectHTMLAttributes<HTMLSelectElement>> = ({ className, ...props }) => (
  <select
    className={cn(
      'w-full rounded-md border border-stealth-border bg-stealth-bg px-2.5 py-1.5 text-sm text-stealth-text focus:outline-none focus:border-emerald-600/70',
      className
    )}
    {...props}
  />
);
