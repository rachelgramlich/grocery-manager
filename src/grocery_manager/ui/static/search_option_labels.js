/*
 * Recipe name typeahead: relabel Streamlit's free-text option.
 *
 * st.selectbox(accept_new_options=True) offers what you typed as "Add: <text>".
 * On Browse recipes that option means "show every recipe whose name contains
 * <text>", so this rewrites the label while the Recipe name box is the open
 * combobox. Other selectboxes keep Streamlit's wording.
 *
 * Confirm the build has it: `window.__gwSearchOptionLabels` is "v1".
 */
(function () {
  var VERSION = "v1";
  if (window.__gwSearchOptionLabels === VERSION) {
    return;
  }
  window.__gwSearchOptionLabels = VERSION;

  var SEARCH_WIDGET = '[class*="st-key-browse_search_"]';
  var ADD_PREFIX = "Add: ";

  function searchBoxIsOpen() {
    var active = document.activeElement;
    return Boolean(active && active.closest && active.closest(SEARCH_WIDGET));
  }

  function relabel() {
    if (!searchBoxIsOpen()) {
      return;
    }
    var options = document.querySelectorAll('[role="option"]');
    for (var i = 0; i < options.length; i++) {
      var walker = document.createTreeWalker(options[i], NodeFilter.SHOW_TEXT);
      var node;
      while ((node = walker.nextNode())) {
        if (node.nodeValue.indexOf(ADD_PREFIX) === 0) {
          var typed = node.nodeValue.slice(ADD_PREFIX.length);
          node.nodeValue = "Show all names containing \u201c" + typed + "\u201d";
        }
      }
    }
  }

  new MutationObserver(relabel).observe(document.body, {
    childList: true,
    subtree: true,
    characterData: true,
  });
})();
