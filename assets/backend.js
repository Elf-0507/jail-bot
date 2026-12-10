// The static-site build replaces this value with the existing API server.
window.JEIL_BACKEND = '';
window.jeilApi = path => new URL(path, window.JEIL_BACKEND || location.origin).href;
