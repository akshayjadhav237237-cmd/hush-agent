import { GITHUB_URL } from '@/data/brand';

/** Public address of the project website. Used for "Back to site" and canonical links. */
export const SITE_URL = 'https://akshayjadhav237237-cmd.github.io/hush-agent/';

/**
 * The docs travel with the dashboard (they are built into the same folder), so these are relative:
 * they work on the website, on a mirror, and offline from the local server.
 */
export const DOCS_URL = './docs/';
export const SECURITY_URL = './security/';
export const PRIVACY_URL = './privacy/';
export const TROUBLESHOOTING_URL = './docs/troubleshooting/';

export const reportProblemUrl = (version: string): string =>
  `${GITHUB_URL}/issues/new?template=bug_report.yml&title=${encodeURIComponent('[bug] ')}&version=${encodeURIComponent(version)}`;
