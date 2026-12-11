/** A minimized window can report empty bounds without resizing on restore. */
export function attachContentLayout(window, getView, headerHeight = 0) {
  let pending;
  const layout = () => {
    const view = getView();
    if (!view || window.isDestroyed() || window.isMinimized()) return;
    const { width, height } = window.getContentBounds();
    if (width <= 0 || height <= headerHeight) return;
    view.setBounds({ x: 0, y: headerHeight, width, height: height - headerHeight });
  };
  const reveal = () => {
    layout();
    // Native restore/show can settle the content rectangle after the event.
    clearImmediate(pending);
    pending = setImmediate(layout);
  };
  window.on('resize', layout);
  window.on('restore', reveal);
  window.on('show', reveal);
  window.once('closed', () => {
    clearImmediate(pending);
    window.removeListener('resize', layout);
    window.removeListener('restore', reveal);
    window.removeListener('show', reveal);
  });
  return layout;
}
