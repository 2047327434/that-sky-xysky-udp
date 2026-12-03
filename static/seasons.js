'use strict';

(function () {
  var select = document.getElementById('season-selected');
  var startInput = document.getElementById('season-start');
  var endInput = document.getElementById('season-end');
  if (!select || !startInput || !endInput) return;

  function nowInput() {
    return new Date().toISOString().slice(0, 16);
  }

  function addDays(value, days) {
    var date = new Date((value || nowInput()) + 'Z');
    date.setUTCDate(date.getUTCDate() + days);
    return date.toISOString().slice(0, 16);
  }

  function isPlaceholder(value) {
    return !value || value.indexOf('2000-') === 0;
  }

  function fillFromSelection() {
    var option = select.options[select.selectedIndex];
    if (!option) return;
    if (isPlaceholder(option.dataset.start)) {
      startInput.value = nowInput();
      endInput.value = addDays(startInput.value, 70);
      return;
    }
    startInput.value = option.dataset.start;
    endInput.value = option.dataset.end;
  }

  function setDuration(days) {
    if (!startInput.value) startInput.value = nowInput();
    endInput.value = addDays(startInput.value, days);
  }

  select.addEventListener('change', fillFromSelection);
  fillFromSelection();

  document.querySelectorAll('[data-season]').forEach(function (button) {
    button.addEventListener('click', function () {
      var target = button.getAttribute('data-season');
      select.value = target;
      fillFromSelection();
      if (button.dataset.start) {
        startInput.value = button.dataset.start;
        endInput.value = button.dataset.end;
      }
      document.getElementById('season-editor').scrollIntoView({ behavior: 'smooth', block: 'start' });
      startInput.focus({ preventScroll: true });
    });
  });

  document.querySelectorAll('[data-days]').forEach(function (button) {
    button.addEventListener('click', function () {
      setDuration(Number(button.getAttribute('data-days')));
    });
  });

  var nowButton = document.querySelector('[data-now]');
  if (nowButton) {
    nowButton.addEventListener('click', function () {
      startInput.value = toInput(new Date().toISOString());
      if (!endInput.value || endInput.value <= startInput.value) setDuration(70);
    });
  }
})();
