import type { MetadataRoute } from 'next';

/**
 * Served at /manifest.webmanifest and linked automatically by Next.
 *
 * Replaces the generator's site.webmanifest, which still carried its
 * "MyWebSite" placeholders. Colours match --color-canvas in globals.css rather
 * than the generator's #ffffff, so the PWA splash matches the app.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'kai — product intelligence',
    short_name: 'kai',
    description:
      'Ask questions about three EU/UK supplement products and review the intelligence table. Every answer cites its source.',
    start_url: '/',
    display: 'standalone',
    background_color: '#f8fafc',
    theme_color: '#f8fafc',
    icons: [
      // "any", not "maskable": the artwork is a full-bleed rounded square with
      // its own shadow, so letting Android crop it to a squircle would round
      // the corners twice and clip the edges.
      { src: '/web-app-manifest-192x192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
      { src: '/web-app-manifest-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
    ],
  };
}
