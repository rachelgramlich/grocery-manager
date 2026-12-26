/*
 * Browse recipes: search as you type.
 *
 * Streamlit's text_input only sends its text on Enter or when it loses focus.
 * For the recipe search box, this presses Enter for you after a short pause in
 * typing, so the grid follows what is typed. Other inputs are left alone.
 *
 * Confirm the build has it: `window.__gwSearchAsYouType` is "v1".
 */
(function () {
  var VERSION = "v1";
  if (window.__gwSearchAsYouType === VERSION) {
    return;
  }
  window.__gwSearchAsYouType = VERSION;

  var SEARCH_WIDGET = '[class*="st-key-browse_search_"]';
  var PAUSE_MS = 350;
  var timer = null;

  function submit(input) {
    if (!input.isConnected) {
      return;
    }
    input.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        code: "Enter",
        keyCode: 13,
        which: 13,
        bubbles: true,
        cancelable: true,
      }),
    );
  }

  document.addEventListener(
    "input",
    function (event) {
      var input = event.target;
      if (!input || !input.closest || !input.closest(SEARCH_WIDGET)) {
        return;
      }
      window.clearTimeout(timer);
      if (event.isComposing) {
        return;
      }
      timer = window.setTimeout(function () {
        submit(input);
      }, PAUSE_MS);
    },
    true,
  );
})();
