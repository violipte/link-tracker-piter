(function() {
    'use strict';

    var TRACKER_URL = (document.currentScript && document.currentScript.src)
        ? new URL(document.currentScript.src).origin
        : '';
    var CHECKOUT_SELECTOR = (document.currentScript && document.currentScript.getAttribute('data-checkout')) || '';

    // Gerar session ID único
    var SESSION_ID = 'pv_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9);

    // Extrair UTMs da URL
    var params = new URLSearchParams(window.location.search);
    var utmData = {
        session_id: SESSION_ID,
        url_pagina: window.location.href.split('?')[0],
        utm_source: params.get('utm_source') || params.get('src') || '',
        utm_medium: params.get('utm_medium') || '',
        utm_campaign: params.get('utm_campaign') || '',
        utm_content: params.get('utm_content') || '',
        dispositivo: /Mobi|Android/i.test(navigator.userAgent) ? 'Mobile' : 'Desktop'
    };

    var scrollMax = 0;
    var startTime = Date.now();
    var lastScrollSent = 0;
    var pageviewRegistered = false;

    function send(endpoint, data) {
        var url = TRACKER_URL + endpoint;
        if (navigator.sendBeacon) {
            navigator.sendBeacon(url, JSON.stringify(data));
        } else {
            var xhr = new XMLHttpRequest();
            xhr.open('POST', url, true);
            xhr.setRequestHeader('Content-Type', 'application/json');
            xhr.send(JSON.stringify(data));
        }
    }

    // 1. Registrar pageview
    function registerPageview() {
        if (pageviewRegistered) return;
        pageviewRegistered = true;
        send('/api/track/pageview', utmData);
    }

    // 2. Monitorar scroll
    function getScrollPercent() {
        var docHeight = Math.max(
            document.body.scrollHeight, document.documentElement.scrollHeight,
            document.body.offsetHeight, document.documentElement.offsetHeight
        );
        var winHeight = window.innerHeight;
        var scrollTop = window.pageYOffset || document.documentElement.scrollTop;
        if (docHeight <= winHeight) return 100;
        return Math.round((scrollTop + winHeight) / docHeight * 100);
    }

    var scrollTimer = null;
    function onScroll() {
        if (scrollTimer) return;
        scrollTimer = setTimeout(function() {
            scrollTimer = null;
            var pct = getScrollPercent();
            if (pct > scrollMax) {
                scrollMax = pct;
                // Enviar a cada 10%
                var rounded = Math.floor(pct / 10) * 10;
                if (rounded > lastScrollSent) {
                    lastScrollSent = rounded;
                    send('/api/track/scroll', {
                        session_id: SESSION_ID,
                        scroll_max: scrollMax
                    });
                }
            }
        }, 300);
    }

    // 3. Monitorar clique no checkout
    function setupCheckoutTracking() {
        if (!CHECKOUT_SELECTOR) return;
        document.addEventListener('click', function(e) {
            var target = e.target.closest(CHECKOUT_SELECTOR);
            if (target) {
                send('/api/track/checkout-click', {
                    session_id: SESSION_ID
                });

                // Repassar src (slug) e sck (session) no link do checkout
                if (target.tagName === 'A' && target.href) {
                    try {
                        var linkUrl = new URL(target.href);
                        var slug = utmData.utm_campaign || utmData.utm_source || '';
                        if (slug && !linkUrl.searchParams.has('src')) {
                            linkUrl.searchParams.set('src', slug);
                        }
                        if (!linkUrl.searchParams.has('sck')) {
                            linkUrl.searchParams.set('sck', SESSION_ID);
                        }
                        target.href = linkUrl.toString();
                    } catch(err) {}
                }
            }
        });
    }

    // 4. Enviar tempo na página ao sair
    function onUnload() {
        var tempo = Math.round((Date.now() - startTime) / 1000);
        send('/api/track/scroll', {
            session_id: SESSION_ID,
            scroll_max: scrollMax,
            tempo_segundos: tempo
        });
    }

    // Inicializar
    registerPageview();
    window.addEventListener('scroll', onScroll, { passive: true });
    setupCheckoutTracking();
    window.addEventListener('beforeunload', onUnload);

    // Também enviar ao visibilitychange (quando minimiza/troca aba)
    document.addEventListener('visibilitychange', function() {
        if (document.visibilityState === 'hidden') {
            onUnload();
        }
    });
})();
