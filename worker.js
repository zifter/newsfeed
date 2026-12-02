// Старый адрес news.zifter.dev отдаёт постоянный редирект на feed.zifter.dev
// с тем же путём и query, чтобы не ломать RSS-подписки и установленные PWA.
// Остальные запросы обслуживают статические файлы.
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.hostname === "news.zifter.dev") {
      url.hostname = "feed.zifter.dev";
      return Response.redirect(url.toString(), 301);
    }
    return env.ASSETS.fetch(request);
  },
};
