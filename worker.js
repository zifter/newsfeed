// Редиректы со старых адресов, чтобы не ломать RSS-подписки, PWA и ссылки:
// - news.zifter.dev → feed.zifter.dev (тот же путь и query);
// - /articles/<slug>/ → /news/<slug>/, /archive/ → /news/ (разделы переехали в /news/, /ideas/ …).
// Остальные запросы обслуживают статические файлы.
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    let moved = false;
    if (url.hostname === "news.zifter.dev") {
      url.hostname = "feed.zifter.dev";
      moved = true;
    }
    if (url.pathname.startsWith("/articles/")) {
      url.pathname = "/news/" + url.pathname.slice("/articles/".length);
      moved = true;
    } else if (url.pathname === "/archive" || url.pathname.startsWith("/archive/")) {
      url.pathname = "/news/";
      moved = true;
    }
    if (moved) return Response.redirect(url.toString(), 301);
    return env.ASSETS.fetch(request);
  },
};
