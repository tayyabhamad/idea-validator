// Development only. In the container this file is replaced at start-up by
// docker/40-write-config.sh, which writes the value of API_BASE_URL.
// The Vite dev server proxies /api to API_PROXY_TARGET, or serves a mock gateway when it is unset.
window.__CONFIG__ = { API_BASE_URL: "/api" };
