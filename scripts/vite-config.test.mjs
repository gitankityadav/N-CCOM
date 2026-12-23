import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { allowedHosts, browserApiUrl, resolveApiUrl, securityHeaders } from './vite-config.mjs';

describe('Vite API URL configuration', () => {
  it('brackets IPv6 backend hosts', () => {
    assert.equal(resolveApiUrl('::1', 8000), 'http://[::1]:8000');
  });

  it('keeps IPv4 and DNS backend hosts unchanged', () => {
    assert.equal(resolveApiUrl('127.0.0.1', 8000), 'http://127.0.0.1:8000');
    assert.equal(resolveApiUrl('api.carecompass.test', 8000), 'http://api.carecompass.test:8000');
  });

  it('preserves an explicitly configured VITE_API_URL', () => {
    assert.equal(
      resolveApiUrl('::1', 8000, 'https://api.example.test/v1/'),
      'https://api.example.test/v1/',
    );
  });

  it('defaults the browser to same-origin calls and keeps an explicit URL', () => {
    assert.equal(browserApiUrl(''), 'same-origin');
    assert.equal(browserApiUrl(' same-origin '), 'same-origin');
    assert.equal(browserApiUrl('https://api.example.test'), 'https://api.example.test');
    assert.throws(() => browserApiUrl('api.example.test'), /absolute URL/);
  });

  it('limits connect-src to self unless a separate API origin is configured', () => {
    assert.match(securityHeaders('same-origin')['Content-Security-Policy'], /connect-src 'self' https:\/\/api\.open-meteo\.com/);
    assert.match(securityHeaders('https://api.example.test/v1')['Content-Security-Policy'], /connect-src 'self' https:\/\/api\.example\.test /);
  });

  it('reads extra allowed host names from a comma list', () => {
    assert.deepEqual(allowedHosts(' .trycloudflare.com, demo.example.test ,'), ['.trycloudflare.com', 'demo.example.test']);
    assert.deepEqual(allowedHosts(''), []);
  });
});
