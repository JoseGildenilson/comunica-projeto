import React from 'react';
import { AlertCircle, AlertTriangle, Info, ShieldAlert, X } from 'lucide-react';

interface AlertBannerProps {
  message: unknown;
  isRateLimit?: boolean;
  type?: 'error' | 'warning' | 'info' | string;
  onClose?: () => void;
}

export const AlertBanner: React.FC<AlertBannerProps> = ({
  message,
  isRateLimit = false,
  type = 'error',
  onClose,
}) => {
  if (!message) return null;

  let displayMessage: string;
  if (typeof message === 'string') {
    displayMessage = message;
  } else if (Array.isArray(message)) {
    displayMessage = message
      .map((item) => (typeof item === 'object' && item !== null ? JSON.stringify(item) : String(item)))
      .join('; ');
  } else if (typeof message === 'object') {
    displayMessage = JSON.stringify(message);
  } else {
    displayMessage = String(message);
  }

  if (!displayMessage.trim()) return null;

  const resolvedType = isRateLimit ? 'warning' : type;

  let containerClass = 'bg-red-950/70 border border-red-500/40 text-red-200';
  let icon = <AlertCircle className="w-4 h-4 text-red-400" />;

  if (isRateLimit) {
    containerClass = 'bg-amber-950/70 border border-amber-500/40 text-amber-200';
    icon = <ShieldAlert className="w-4 h-4 text-amber-400" />;
  } else if (resolvedType === 'warning') {
    containerClass = 'bg-amber-950/70 border border-amber-500/40 text-amber-200';
    icon = <AlertTriangle className="w-4 h-4 text-amber-400" />;
  } else if (resolvedType === 'info') {
    containerClass = 'bg-blue-950/70 border border-blue-500/40 text-blue-200';
    icon = <Info className="w-4 h-4 text-blue-400" />;
  }

  return (
    <div
      role="alert"
      className={`p-3.5 rounded-xl flex items-start gap-2.5 text-xs transition-all ${containerClass}`}
    >
      <div className="shrink-0 mt-0.5">{icon}</div>
      <div className="flex-1 font-medium leading-relaxed">{displayMessage}</div>
      {onClose && (
        <button
          onClick={onClose}
          type="button"
          aria-label="Fechar alerta"
          className="shrink-0 p-1 hover:bg-white/10 rounded-lg transition-colors text-zinc-400 hover:text-white"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
};
