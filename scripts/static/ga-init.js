/* RentRiskAtlas — Google Consent Mode v2 + Google Analytics 4 init.
   Loaded as a same-origin script so the page CSP can stay
   script-src 'self' https://www.googletagmanager.com (no unsafe-inline).
   analytics_storage is denied until the visitor accepts in the consent banner.
   page_location is sent without the query string or fragment: the county
   explorer writes the search text into ?q= via history.replaceState, and that
   user-typed text must never leave the browser in an analytics hit. */
(function () {
  'use strict';
  window.dataLayer = window.dataLayer || [];
  function gtag() { window.dataLayer.push(arguments); }
  window.gtag = gtag;
  gtag('consent', 'default', {
    ad_storage: 'denied',
    ad_user_data: 'denied',
    ad_personalization: 'denied',
    analytics_storage: 'denied',
    wait_for_update: 500
  });
  try {
    if (window.localStorage.getItem('rentriskatlas_consent') === 'granted') {
      gtag('consent', 'update', { analytics_storage: 'granted' });
    }
  } catch (e) { /* storage blocked */ }
  var GA_ID = 'G-MY6WX80BKC';
  gtag('js', new Date());
  gtag('config', GA_ID, {
    page_location: window.location.origin + window.location.pathname
  });
  window.rltTrack = window.rltTrack || function (name, params) {
    try { gtag('event', name, params || {}); } catch (e) { /* analytics must never break the page */ }
  };
  try {
    var s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id=' + GA_ID;
    document.head.appendChild(s);
  } catch (e) { /* ignore */ }
})();
