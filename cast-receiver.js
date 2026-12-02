/* Load after Google's Cast Web Receiver SDK on the registered page. */
(() => {
  const framework = window.cast?.framework;
  if (!framework) {
    return;
  }
  framework.CastReceiverContext.getInstance().start({
    disableIdleTimeout: true,
  });
})();
