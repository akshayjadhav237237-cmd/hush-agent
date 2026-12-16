import React, { useRef, useState, useEffect } from 'react';
import { useIsClient } from './useIsClient';
import { useReducedMotion } from './useReducedMotion';

export interface VideoBgProps {
  mp4Src: string;
  webmSrc?: string;
  posterSrc: string;
  alt?: string;
  className?: string;
  overlayGradient?: boolean;
  caption?: React.ReactNode;
}

export const VideoBg: React.FC<VideoBgProps> = ({
  mp4Src,
  webmSrc,
  posterSrc,
  alt = 'Background video',
  className = '',
  overlayGradient = false,
  caption,
}) => {
  const videoRef = useRef<HTMLVideoElement>(null);
  const reducedMotion = useReducedMotion();

  // Check Save-Data header or client connection preference
  const [saveData, setSaveData] = useState(false);

  useEffect(() => {
    if (typeof navigator !== 'undefined' && 'connection' in navigator) {
      const conn = (navigator as unknown as { connection?: { saveData?: boolean } }).connection;
      if (conn?.saveData) {
        setSaveData(true);
      }
    }
  }, []);

  // The pre-rendered page holds the poster only. The video is added once the browser is idle after hydration, so a
  // visitor who prefers reduced motion or has Save-Data on never starts downloading it, and the video does not compete
  // with hydration or the poster paint.
  const isClient = useIsClient();
  const [idleReady, setIdleReady] = useState(false);

  useEffect(() => {
    if (!isClient || reducedMotion || saveData) return;

    const win = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };

    if (typeof win.requestIdleCallback === 'function') {
      const id = win.requestIdleCallback(() => setIdleReady(true), { timeout: 1500 });
      return () => win.cancelIdleCallback?.(id);
    }

    const timer = window.setTimeout(() => setIdleReady(true), 200);
    return () => window.clearTimeout(timer);
  }, [isClient, reducedMotion, saveData]);

  const shouldShowVideo = isClient && idleReady && !reducedMotion && !saveData;

  // Autoplay with play() call in useEffect and retry on user interaction if blocked
  useEffect(() => {
    const video = videoRef.current;
    if (!video || !shouldShowVideo) return;

    // Explicitly guarantee muted state for autoplay compliance
    video.defaultMuted = true;
    video.muted = true;

    let unmounted = false;
    let cleanupListeners: (() => void) | null = null;

    const attemptPlay = () => {
      if (unmounted) return;
      const playPromise = video.play();
      if (playPromise !== undefined) {
        playPromise
          .then(() => {})
          .catch(() => {
            // Autoplay rejected (e.g. browser policy) - retry on first user interaction
            const onUserInteraction = () => {
              if (cleanupListeners) {
                cleanupListeners();
                cleanupListeners = null;
              }
              if (!unmounted && video.paused) {
                video.play().catch(() => {});
              }
            };

            const events = ['pointerdown', 'keydown', 'touchstart', 'click'] as const;
            events.forEach((evt) => {
              window.addEventListener(evt, onUserInteraction, { once: true, passive: true });
            });

            cleanupListeners = () => {
              events.forEach((evt) => {
                window.removeEventListener(evt, onUserInteraction);
              });
            };
          });
      }
    };

    attemptPlay();

    return () => {
      unmounted = true;
      if (cleanupListeners) {
        cleanupListeners();
      }
    };
  }, [shouldShowVideo]);

  // IntersectionObserver to pause when offscreen and resume when visible
  useEffect(() => {
    const video = videoRef.current;
    if (!video || !shouldShowVideo) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const [entry] = entries;
        if (entry.isIntersecting) {
          video.play().catch(() => {});
        } else {
          video.pause();
        }
      },
      { threshold: 0.15 }
    );

    observer.observe(video);
    return () => observer.disconnect();
  }, [shouldShowVideo]);

  const isAbsolute = className.includes('absolute');
  const containerClasses = [
    !isAbsolute && 'relative',
    'w-full h-full overflow-hidden',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className={containerClasses}>
      {/* Poster image as fallback and LCP paint */}
      <img
        src={posterSrc}
        alt={alt}
        className="absolute inset-0 w-full h-full object-cover object-center"
        loading="eager"
        fetchPriority="high"
      />

      {/* Video Element rendered only when reduced motion & save data allow */}
      {shouldShowVideo && (
        <video
          ref={videoRef}
          autoPlay
          muted
          loop
          playsInline
          preload="auto"
          poster={posterSrc}
          className="absolute inset-0 w-full h-full object-cover object-center"
          aria-hidden="true"
        >
          {/*
            WebM first. The browser takes the first source it can play, and for the hero the WebM is about 17 times smaller than
            the MP4 (under 1 MB against 16 MB). Browsers that cannot play WebM skip it and use the MP4.
          */}
          {webmSrc && <source src={webmSrc} type="video/webm" />}
          <source src={mp4Src} type="video/mp4" />
        </video>
      )}

      {/* Optional Gradient Overlay for text contrast */}
      {overlayGradient && (
        <div
          className="absolute inset-0 bg-gradient-to-t from-black/90 via-black/40 to-black/20 pointer-events-none"
          aria-hidden="true"
        />
      )}

      {/* Caption if provided */}
      {caption && <div className="absolute z-10">{caption}</div>}
    </div>
  );
};
