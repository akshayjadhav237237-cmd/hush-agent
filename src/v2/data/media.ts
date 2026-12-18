export interface MediaAsset {
  src: string;
  webm: string;
  poster: string;
  width: number;
  height: number;
}

// The server copy used for pre-rendering is built with an absolute base, but the page uses relative paths so it works
// under any address (a sub-path on GitHub Pages, the Vercel root, a local folder).
const base = import.meta.env.SSR ? './' : import.meta.env.BASE_URL || './';
const prefix = base.endsWith('/') ? base : `${base}/`;

export const HERO_MEDIA: MediaAsset = {
  src: `${prefix}v2/media/hero.mp4`,
  webm: `${prefix}v2/media/hero.webm`,
  poster: `${prefix}v2/media/hero-poster.webp`,
  width: 1920,
  height: 1080,
};

export const BENTO_MEDIA: MediaAsset = {
  src: `${prefix}v2/media/bento.mp4`,
  webm: `${prefix}v2/media/bento.webm`,
  poster: `${prefix}v2/media/bento-poster.webp`,
  width: 1280,
  height: 720,
};

/** The cursor and control window, rendered by the agent's own drawing code (agent/core/overlay_*.py). */
export const OVERLAY_PREVIEW = {
  src: `${prefix}v2/media/overlay-preview.webp`,
  width: 1600,
  height: 900,
  /** A closer crop for narrow screens, where the full picture makes the window too small to read. */
  mobileSrc: `${prefix}v2/media/overlay-preview-mobile.webp`,
  mobileWidth: 1160,
  mobileHeight: 730,
};
