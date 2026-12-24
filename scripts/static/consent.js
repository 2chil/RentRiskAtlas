/* ============================================================
   RentRiskAtlas — cookie consent banner (Google Consent Mode v2)
   ------------------------------------------------------------
   • Consent defaults are set to denied in assets/ga-init.js
     before the GA4 tag is configured, and a saved "granted"
     choice is restored from localStorage.
   • This file draws the small bottom banner the first time a
     visitor arrives (no choice stored yet), saves the choice in
     localStorage (key: rentriskatlas_consent) and tells Google
     Consent Mode through gtag('consent', 'update', ...).
   • The footer gets a "Cookie settings" button next to its
     Privacy policy link that reopens the banner so the choice
     can be changed at any time.
   • No external requests and no cookies of our own.
   ============================================================ */
(function () {
  'use strict';

  var STORAGE_KEY = 'rentriskatlas_consent';
  var banner = null;
  var hideTimer = null;

  function readChoice() {
    try {
      var value = window.localStorage.getItem(STORAGE_KEY);
      return (value === 'granted' || value === 'denied') ? value : null;
    } catch (err) {
      return null;
    }
  }

  function storeChoice(value) {
    try { window.localStorage.setItem(STORAGE_KEY, value); } catch (err) { /* private mode */ }
  }

  function updateConsent(value) {
    if (typeof window.gtag !== 'function') return;
    try {
      window.gtag('consent', 'update', {
        analytics_storage: value === 'granted' ? 'granted' : 'denied'
      });
    } catch (err) { /* analytics must never break the page */ }
  }

  function privacyHref() {
    var links = document.querySelectorAll('.site-footer a[href]');
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute('href') || '';
      if (href === 'privacy.html' || href.slice(-13) === '/privacy.html') {
        return href + '#cookies';
      }
    }
    return 'privacy.html#cookies';
  }

  function buildBanner() {
    var node = document.createElement('div');
    node.className = 'cookie-banner';
    node.id = 'cookie-banner';
    node.setAttribute('role', 'region');
    node.setAttribute('aria-label', 'Cookie consent');
    node.hidden = true;
    node.innerHTML =
      '<div class="cookie-banner__inner">' +
        '<p class="cookie-banner__text">We use Google Analytics cookies — only if you accept — to count visits and see which pages are used. What you search or filter on the county explorer is never sent to Google. ' +
          '<a href="' + privacyHref() + '">Privacy policy</a></p>' +
        '<div class="cookie-banner__actions">' +
          '<button type="button" class="btn" data-consent-choice="denied">Decline</button>' +
          '<button type="button" class="btn primary" data-consent-choice="granted">Accept</button>' +
        '</div>' +
      '</div>';
    node.addEventListener('click', function (event) {
      var target = event.target;
      var button = target && target.closest ? target.closest('[data-consent-choice]') : null;
      if (!button) return;
      choose(button.getAttribute('data-consent-choice'));
    });
    return node;
  }

  function showBanner() {
    if (!banner) return;
    if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
    banner.hidden = false;
    void banner.offsetHeight; /* let the slide-up transition run */
    banner.classList.add('is-open');
  }

  function hideBanner() {
    if (!banner) return;
    banner.classList.remove('is-open');
    if (hideTimer) clearTimeout(hideTimer);
    hideTimer = setTimeout(function () {
      hideTimer = null;
      if (!banner.classList.contains('is-open')) banner.hidden = true;
    }, 250);
  }

  function choose(value) {
    var hadFocus = banner && banner.contains(document.activeElement);
    storeChoice(value);
    updateConsent(value);
    hideBanner();
    if (hadFocus) {
      var settings = document.querySelector('[data-cookie-settings]');
      if (settings) settings.focus();
    }
  }

  function addCookieSettingsLink() {
    var links = document.querySelectorAll('.site-footer a[href]');
    var privacyLink = null;
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute('href') || '';
      if (href === 'privacy.html' || href.slice(-13) === '/privacy.html') {
        privacyLink = links[i];
        break;
      }
    }
    if (!privacyLink || !privacyLink.parentNode) return;
    var item = privacyLink.parentNode;
    if (item.querySelector('[data-cookie-settings]')) return;
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'link-btn';
    button.setAttribute('data-cookie-settings', '');
    button.textContent = 'Cookie settings';
    button.addEventListener('click', showBanner);
    if (privacyLink.nextSibling) {
      item.insertBefore(button, privacyLink.nextSibling);
    } else {
      item.appendChild(button);
    }
  }

  function init() {
    if (document.getElementById('cookie-banner')) return;
    banner = buildBanner();
    document.body.appendChild(banner);
    addCookieSettingsLink();
    if (!readChoice()) showBanner();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
