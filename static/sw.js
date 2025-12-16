// Nombre del cache
const CACHE_NAME = 'navidad-app-v3';

// Evento de Instalación
self.addEventListener('install', (event) => {
    self.skipWaiting(); // Activar inmediatamente
});

// Evento de Activación
self.addEventListener('activate', (event) => {
    event.waitUntil(clients.claim());
});

// Interceptor de peticiones (Necesario para PWA)
self.addEventListener('fetch', (event) => {
    // Simplemente pasamos la petición a la red.
    // Para una app de ventas en tiempo real, no queremos cachear 
    // el HTML del dashboard para evitar vender tickets ya vendidos.
    event.respondWith(fetch(event.request));
});