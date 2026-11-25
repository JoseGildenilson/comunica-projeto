import React from 'react';
import { render, act } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { AnimatedCounter } from '../components/AnimatedCounter';

describe('AnimatedCounter', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('renderiza 0 quando value for 0', () => {
    const { container } = render(<AnimatedCounter value={0} />);
    expect(container.textContent).toBe('0');
  });

  it('cancela animation frame no cleanup para evitar memory leak', () => {
    const cancelSpy = vi.spyOn(window, 'cancelAnimationFrame');
    const { unmount } = render(<AnimatedCounter value={100} duration={600} />);

    unmount();
    expect(cancelSpy).toHaveBeenCalled();
  });
});
