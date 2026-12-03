'use strict';
(function () {
  var action = document.getElementById('official-action');
  var payload = document.getElementById('official-payload');
  var format = document.getElementById('official-format');
  if (!action || !payload) return;
  action.addEventListener('change', function () {
    var option = action.options[action.selectedIndex];
    try { payload.value = JSON.stringify(JSON.parse(option.getAttribute('data-example') || '{}'), null, 2); } catch (error) { payload.value = option.getAttribute('data-example') || '{}'; }
  });
  format.addEventListener('click', function () {
    try { payload.value = JSON.stringify(JSON.parse(payload.value), null, 2); } catch (error) { payload.focus(); }
  });
}());
