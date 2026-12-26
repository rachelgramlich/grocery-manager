/*
 * Close the sidebar after a page link is tapped on a phone.
 *
 * On phone-width screens Streamlit draws the sidebar over the page, and changing a
 * widget inside it leaves it open. This presses the sidebar's own collapse button once
 * a page link is chosen (tapping the current page closes it too). On wider screens the
 * sidebar sits beside the page, so it is left alone.
 *
 * Confirm the build has it: `window.__gwSidebarAutocollapse` is "v1".
 */
(function () {
  var VERSION = "v1";
  if (window.__gwSidebarAutocollapse === VERSION) {
    return;
  }
  window.__gwSidebarAutocollapse = VERSION;

  // Streamlit's own breakpoint for the overlay sidebar.
  var OVERLAY_SIDEBAR = "(max-width: 768px)";
  var PAGE_LINK =
    '[data-testid="stSidebar"] [class*="st-key-global_global_page_picker"] ' +
    'label[data-testid="stRadioOption"]';
  var COLLAPSE_BUTTON =
    '[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button';

  var timer = null;

  function collapse() {
    var button = document.querySelector(COLLAPSE_BUTTON);
    if (button) {
      button.click();
    }
  }

  // Capture phase: Streamlit's radio stops the click before it bubbles up to here.
  document.addEventListener(
    "click",
    function (event) {
      var target = event.target;
      if (!target || !target.closest || !target.closest(PAGE_LINK)) {
        return;
      }
      if (!window.matchMedia(OVERLAY_SIDEBAR).matches) {
        return;
      }
      // Let Streamlit handle the page change first. One tap can fire two clicks (row and
      // radio input), so restart the timer rather than pressing the button twice.
      window.clearTimeout(timer);
      timer = window.setTimeout(collapse, 0);
    },
    true
  );
})();
