if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch((error) => {
    console.warn("Не удалось включить офлайн-режим.", error);
  });
}
