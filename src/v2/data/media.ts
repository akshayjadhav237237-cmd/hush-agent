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
