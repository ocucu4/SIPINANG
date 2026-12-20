/* SIPINANG progressive enhancements; core forms remain usable without JavaScript. */
(function () {
  'use strict';

  const menuToggle = document.querySelector('[data-menu-toggle]');
  const navLinks = document.querySelector('[data-nav-links]');
  if (menuToggle && navLinks) {
    menuToggle.addEventListener('click', function () {
      const isOpen = navLinks.classList.toggle('open');
      menuToggle.setAttribute('aria-expanded', String(isOpen));
      menuToggle.setAttribute('aria-label', isOpen ? 'Tutup navigasi' : 'Buka navigasi');
    });
    navLinks.addEventListener('click', function (event) {
      if (event.target.closest('a')) {
        navLinks.classList.remove('open');
        menuToggle.setAttribute('aria-expanded', 'false');
        menuToggle.setAttribute('aria-label', 'Buka navigasi');
      }
    });
  }

  const diagnosisForm = document.querySelector('[data-diagnosis-form]');
  if (diagnosisForm) {
    const selects = Array.from(diagnosisForm.querySelectorAll('[data-confidence-select]'));
    const counter = diagnosisForm.querySelector('[data-selected-count]');
    const search = diagnosisForm.querySelector('[data-symptom-search]');
    const rows = Array.from(diagnosisForm.querySelectorAll('[data-symptom-row]'));
    const emptyFilter = diagnosisForm.querySelector('[data-empty-filter]');

    const updateCount = function () {
      const selected = selects.filter(function (select) {
        return Number.parseFloat(select.value || '0') > 0;
      }).length;
      if (counter) counter.textContent = String(selected);
    };

    selects.forEach(function (select) {
      select.addEventListener('change', updateCount);
    });

    const updateFilter = function () {
      const query = search ? search.value.trim().toLocaleLowerCase('id') : '';
      let visible = 0;
      rows.forEach(function (row) {
        const haystack = (row.dataset.search || '').toLocaleLowerCase('id');
        const match = !query || haystack.includes(query);
        row.hidden = !match;
        if (match) visible += 1;
      });
      if (emptyFilter) emptyFilter.hidden = visible !== 0;
    };
    if (search) search.addEventListener('input', updateFilter);

    const submit = diagnosisForm.querySelector('button[type="submit"]');
    const refreshForm = function () {
      updateCount();
      updateFilter();
      if (submit) submit.disabled = false;
    };
    diagnosisForm.addEventListener('submit', function () {
      if (submit) submit.disabled = true;
    });
    diagnosisForm.addEventListener('reset', function () {
      // The browser restores field values after the reset event.
      window.setTimeout(refreshForm, 0);
    });
    window.addEventListener('pageshow', refreshForm);
    refreshForm();
  }

  const infoSearch = document.querySelector('[data-information-search]');
  if (infoSearch) {
    const diseaseItems = Array.from(document.querySelectorAll('[data-information-item]'));
    const symptomRows = Array.from(document.querySelectorAll('[data-symptom-info-row]'));
    const noDisease = document.querySelector('[data-empty-information]');
    const noSymptom = document.querySelector('[data-empty-symptom-info]');
    infoSearch.addEventListener('input', function () {
      const query = infoSearch.value.trim().toLocaleLowerCase('id');
      let diseaseMatches = 0;
      let symptomMatches = 0;
      diseaseItems.forEach(function (item) {
        const visible = !query || (item.dataset.search || '').toLocaleLowerCase('id').includes(query);
        item.hidden = !visible;
        if (visible) diseaseMatches += 1;
      });
      symptomRows.forEach(function (item) {
        const visible = !query || (item.dataset.search || '').toLocaleLowerCase('id').includes(query);
        item.hidden = !visible;
        if (visible) symptomMatches += 1;
      });
      if (noDisease) noDisease.hidden = diseaseMatches !== 0;
      if (noSymptom) noSymptom.hidden = symptomMatches !== 0;
    });
  }

  document.querySelectorAll('[data-admin-filter]').forEach(function (input) {
    const type = input.dataset.adminFilter;
    const list = document.querySelector('[data-admin-list="' + type + '"]');
    const empty = document.querySelector('[data-admin-empty="' + type + '"]');
    if (!list) return;
    const items = Array.from(list.querySelectorAll('[data-filter-item]'));
    input.addEventListener('input', function () {
      const query = input.value.trim().toLocaleLowerCase('id');
      let visible = 0;
      items.forEach(function (item) {
        const match = !query || (item.dataset.search || '').toLocaleLowerCase('id').includes(query);
        item.hidden = !match;
        if (match) visible += 1;
      });
      if (empty) empty.hidden = visible !== 0;
    });
  });

  const workbookInput = document.querySelector('[data-workbook-input]');
  const fileSelected = document.querySelector('[data-file-selected]');
  if (workbookInput && fileSelected) {
    workbookInput.addEventListener('change', function () {
      fileSelected.textContent = workbookInput.files && workbookInput.files.length
        ? 'File dipilih: ' + workbookInput.files[0].name
        : 'Belum ada file dipilih.';
    });
  }
}());
