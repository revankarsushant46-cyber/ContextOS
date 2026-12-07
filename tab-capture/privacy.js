'use strict';

const hiddenRoute = /(?:^|[-_./])(?:oauth2?|login|log-in|signin|sign-in|auth|accounts?|callback|register|sign-up|signup|checkout|billing|payment|password|reset|token|verify|2fa|mfa|inbox|mail|dm|messages|settings|profile)(?:$|[-_./])/i;
const hiddenHosts = new Set(['login', 'signin', 'auth', 'account', 'accounts', 'mail', 'webmail', 'outlook']);

function safeTabUrl(value) {
  try {
    const url = new URL(value);
    if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) return '';
    if (url.origin === 'http://127.0.0.1:8765' && url.pathname === '/') return '';
    const path = decodeURIComponent(url.pathname);
    if (hiddenRoute.test(path) || /[@?#]/.test(path) || url.hostname.split('.').some(label => hiddenHosts.has(label)) ||
        path.split('/').some(segment => /^[\w=-]{24,}$/.test(segment))) return '';
    return `${url.origin}${url.pathname}`.length <= 500 ? `${url.origin}${url.pathname}` : '';
  } catch {
    return '';
  }
}
