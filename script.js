// ParkSmart frontend using exported MySQL parking data.
const hourSelect = document.getElementById('hourSelect');
const dateSelect = document.getElementById('dateSelect');
const sortSelect = document.getElementById('sortSelect');
const searchInput = document.getElementById('search');
const garageGrid = document.getElementById('garageGrid');
const hourChart = document.getElementById('hourChart');
const typeSelect = document.getElementById('typeSelect');
const paymentSelect = document.getElementById('paymentSelect');
const statusSelect = document.getElementById('statusSelect');
const operatingSelect = document.getElementById('operatingSelect');
const datasetSelect = document.getElementById('datasetSelect');

// Active dataset used throughout the website.
let activeHourly = PARKSMART_HOURLY;
let activeGarages = PARKSMART_GARAGES;

function formatHour(hour) {
  return `${hour % 12 || 12}:00 ${hour < 12 ? 'AM' : 'PM'}`;
}

function statusFor(percent) {
  if (percent >= 60) return {label:'Plenty of space', cls:'green'};
  if (percent >= 30) return {label:'Moderate', cls:'amber'};
  return {label:'Usually busy', cls:'red'};
}

// Returns the garage's average availability for the selected hour.
function historicalAvailability(garage, hour) {
  const available = garage.hourly[hour];
  return Math.round(available);
}

// Format exported dates without shifting time zones.
function formatDate(date) {
  return new Date(date + 'T00:00:00').toLocaleDateString(
    'en-US',
    {
      month: 'long',
      day: 'numeric',
      year: 'numeric'
    }
  );
}

// Read the operating status calculated by MySQL.
function operatingStatus(garage, date, hour) {
  if (!date) {
    return {
      message: 'Select a date to check operating status',
      cls: 'neutral'
    };
  }

  const message =
    garage.statusByDate?.[date]?.[hour] ||
    'Status unavailable';

  let cls = 'amber';

  if (message.startsWith('CLOSED')) {
    cls = 'red';
  } else if (message.startsWith('OPEN')) {
    cls = 'green';
  }

  return { message, cls };
}

// Calculate usable availability based on operating status.
function effectiveAvailability(garage, date, hour) {
  const historical = historicalAvailability(garage, hour);
  const operating = operatingStatus(garage, date, hour);

  // Fully closed garages have no usable parking spaces.
  if (operating.message.startsWith('CLOSED')) {
    return 0;
  }

  // Estimate usable availability during partial closures.
  if (operating.message.startsWith('PARTIAL')) {
    const match = operating.message.match(/PARTIAL:\s*(\d+)/);

    if (match && garage.capacity > 0) {
      const closedSpaces = Number(match[1]);

      const historicalFree =
        garage.capacity * historical / 100;

      const adjustedFree =
        Math.max(0, historicalFree - closedSpaces);

      return Math.round(
        adjustedFree / garage.capacity * 100
      );
    }
  }

  return historical;
}

// Updates dashboard statistics using the loaded parking dataset.
function renderDashboard(hour) {
  const currentHour = activeHourly.find(
    row => row.hour === hour
  );

  const busiestHour = activeHourly.reduce(
    (lowest, row) =>
      row.available < lowest.available ? row : lowest
  );

  const average = currentHour.available.toFixed(2) + '%';
  const isSynthetic = datasetSelect.value === 'synthetic';

  document.getElementById('locationCount').textContent =
    activeGarages.length;

  document.getElementById('locationDescription').textContent =
  isSynthetic
    ? 'Simulated parking locations'
    : 'Historical parking locations';

  document.getElementById('heroHourLabel').textContent =
    `Typical availability at ${formatHour(hour)}`;

  document.getElementById('heroAvailability').textContent =
    average;

  document.getElementById('hourAverage').textContent =
    average;

  document.getElementById('selectedHourLabel').textContent =
    `At ${formatHour(hour)} · ${isSynthetic ? 'simulated' : 'historical'}`;

  document.getElementById('crowdedHour').textContent =
    formatHour(busiestHour.hour);

  // Update dataset information and the available time range.
  document.getElementById('datasetYear').textContent =
    isSynthetic ? 'Synthetic' : '2016';

  document.getElementById('datasetSource').textContent =
    isSynthetic
      ? 'Simulated parking data'
      : 'UCI Parking Birmingham';

  document.getElementById('chartHourRange').textContent =
    `${formatHour(activeHourly[0].hour)} – ${
      formatHour(activeHourly[activeHourly.length - 1].hour)
    }`;

  document.querySelector('.demo-tag').textContent =
    isSynthetic ? 'Synthetic data demo' : 'Historical data demo';
}

// Safely display database text inside HTML templates.
function escapeHtml(value) {
  const element = document.createElement('div');
  element.textContent = String(value);
  return element.innerHTML;
}

// Filters, sorts, and displays parking locations.
function renderGarages() {
  const hour = Number(hourSelect.value);
  const term = searchInput.value.trim().toLowerCase();
  const isSynthetic = datasetSelect.value === 'synthetic';

  const garages = activeGarages.filter(g => {
    const matchesSearch = [
      g.name, g.code, g.area, g.parkingType, g.payment
    ].some(s => String(s ?? '').toLowerCase().includes(term));

    const matchesType =
      typeSelect.value === 'all' ||
      g.parkingType === typeSelect.value;

    const matchesPayment =
      paymentSelect.value === 'all' ||
      g.payment === paymentSelect.value;

    const availability = effectiveAvailability(g, dateSelect.value, hour);

    const matchesStatus =
      statusSelect.value === 'all' ||
      (statusSelect.value === 'high' && availability >= 60) ||
      (statusSelect.value === 'moderate' &&
        availability >= 30 && availability < 60) ||
      (statusSelect.value === 'busy' && availability < 30);

    // Filter using the operating status calculated by MySQL.
    const operating = operatingStatus(g, dateSelect.value, hour);

    const matchesOperating =
      !dateSelect.value ||
      operatingSelect.value === 'all' ||
      operating.message.toLowerCase().startsWith(
        operatingSelect.value
      );

    return matchesSearch && matchesType &&
      matchesPayment && matchesStatus && matchesOperating;
  });

  // Sort garages using closure-aware availability.
  garages.sort((a, b) =>
    sortSelect.value === 'name'
      ? a.name.localeCompare(b.name)
      : sortSelect.value === 'busy'
      ? effectiveAvailability(a, dateSelect.value, hour) -
        effectiveAvailability(b, dateSelect.value, hour)
      : effectiveAvailability(b, dateSelect.value, hour) -
        effectiveAvailability(a, dateSelect.value, hour)
  );

  document.getElementById('resultsLabel').textContent =
    `${garages.length} of ${activeGarages.length} locations shown`;

  garageGrid.innerHTML = garages.length ? garages.map(g => {
    const pct = effectiveAvailability(
      g, dateSelect.value, hour
    );

    const operating = operatingStatus(
      g, dateSelect.value, hour
    );

    const isClosed = operating.message.startsWith('CLOSED');
    const isPartial = operating.message.startsWith('PARTIAL');

    const status = isClosed
      ? {label: 'Unavailable for parking', cls: 'red'}
      : statusFor(pct);

    return `
      <article class="garage-card">
        <div class="garage-top">
          <span class="garage-symbol">P</span>
          <span class="status ${status.cls}">${status.label}</span>
        </div>

        <h3>${escapeHtml(g.name)}</h3>
        <p class="garage-area">${isSynthetic ? 'Simulated location' : escapeHtml(g.area)} · ${escapeHtml(g.code)}</p>
        <p class="operating-status ${operating.cls}">
          ${escapeHtml(operating.message)}
        </p>

        <div class="garage-tags">
          <span>${
            g.parkingType === 'general'
              ? 'General parking'
              : g.parkingType === 'permit'
              ? 'Permit parking'
              : 'Reserved parking'
          }</span>
          <span>${g.payment === 'paid' ? 'Paid' : 'Free'}</span>
        </div>

        <div class="garage-percent">
          ${pct}% <span>${
            isClosed
              ? 'available during closure'
              : isPartial
              ? 'estimated usable availability'
              : isSynthetic
              ? 'simulated availability'
              : 'historically available'
          }</span>
        </div>

        <div class="progress">
          <div class="progress-fill ${status.cls}"
            style="width:${pct}%"></div>
        </div>

        <div class="garage-bottom">
          <span>Capacity: ${g.capacity} spaces</span>
          <span>${
            isClosed
              ? 'Closed'
              : isPartial
              ? 'Adjusted estimate'
              : isSynthetic
              ? 'Simulated average'
              : 'Historical average'
          }</span>
        </div>

        <button type="button" class="details-button"
          data-garage-id="${g.id}"
          aria-label="View details for this garage">
          View details <span aria-hidden="true">↗</span>
        </button>
      </article>`;
  }).join('') : '<p class="empty">No garages match your search.</p>';

  renderChart(hour);
  renderDashboard(hour);
}

// Displays overall parking trends for the selected dataset.
function renderChart(selectedHour) {
  hourChart.innerHTML = activeHourly.map(row => `
    <div class="chart-column">
      <span class="chart-value">${
        row.hour === selectedHour
          ? row.available.toFixed(1) + '%'
          : ''
      }</span>

      <div class="chart-bar ${
        row.hour === selectedHour ? 'active' : ''
      }"
        style="height:${row.available}%"
        title="${formatHour(row.hour)}: ${row.available}% available">
      </div>

      <span class="chart-hour">
        ${row.hour % 12 || 12}${row.hour < 12 ? 'a' : 'p'}
      </span>
    </div>
  `).join('');
}

// Operating status filtering requires a selected date.
function updateOperatingFilter() {
  operatingSelect.disabled = !dateSelect.value;

  if (!dateSelect.value) {
    operatingSelect.value = 'all';
  }
}

// Populate dates and hours from the currently selected dataset.
function populateDatasetOptions() {
  dateSelect.replaceChildren();
  hourSelect.replaceChildren();

  const availableDates = [
    ...new Set(
      activeGarages.flatMap(
        garage => Object.keys(garage.statusByDate || {})
      )
    )
  ].sort();

  // Allow users to explore data without selecting a date.
  const defaultDateOption = document.createElement('option');
  defaultDateOption.value = '';
  defaultDateOption.textContent = 'No specific date';
  dateSelect.appendChild(defaultDateOption);

  // Add dates supported by the exported database.
  availableDates.forEach(date => {
    const option = document.createElement('option');

    option.value = date;
    option.textContent = formatDate(date);

    dateSelect.appendChild(option);
  });

  dateSelect.value = '';

  // Populate the time selector using the available hours.
  activeHourly.forEach(row => {
    const option = document.createElement('option');
    option.value = row.hour;
    option.textContent = formatHour(row.hour);
    option.selected = row.hour === 14;
    hourSelect.appendChild(option);
  });

  updateOperatingFilter();
}

// Reset search and parking filters without changing datasets.
function resetParkingFilters() {
  searchInput.value = '';
  dateSelect.value = '';
  typeSelect.value = 'all';
  paymentSelect.value = 'all';
  statusSelect.value = 'all';
  operatingSelect.value = 'all';
  sortSelect.value = 'available';

  updateOperatingFilter();
}

// Switch between historical and simulated parking datasets.
function switchDataset() {
  const isSynthetic = datasetSelect.value === 'synthetic';

  activeHourly = isSynthetic
    ? SYNTHETIC_HOURLY
    : PARKSMART_HOURLY;

  activeGarages = isSynthetic
    ? SYNTHETIC_GARAGES
    : PARKSMART_GARAGES;

  resetParkingFilters();
  populateDatasetOptions();
  renderGarages();
}

dateSelect.addEventListener('change', () => {
  updateOperatingFilter();
  renderGarages();
});

operatingSelect.addEventListener('change', renderGarages);
datasetSelect.addEventListener('change', switchDataset);

// Refresh the results when a filter changes.
[hourSelect, sortSelect, typeSelect, paymentSelect, statusSelect]
  .forEach(el => el.addEventListener('change', renderGarages));

searchInput.addEventListener('input', renderGarages);

document.getElementById('resetFilters').addEventListener('click', () => {
  resetParkingFilters();
  renderGarages();
});

// Load the historical dataset when the website first opens.
datasetSelect.value = 'historical';
populateDatasetOptions();
renderGarages();

// Accessible garage-details popup.
const garageDialog = document.getElementById('garageDialog');
const closeDialogButton = document.getElementById('closeDialog');
let previousFocus = null;

function showGarageDetails(garage) {
  const hour = Number(hourSelect.value);
  const isSynthetic = datasetSelect.value === 'synthetic';

  // Calculate availability using the selected date and operating status.
  const pct = effectiveAvailability(
    garage, dateSelect.value, hour
  );

  const operating = operatingStatus(
    garage, dateSelect.value, hour
  );

  const isClosed = operating.message.startsWith('CLOSED');
  const isPartial = operating.message.startsWith('PARTIAL');

  const status = isClosed
    ? {label: 'Unavailable for parking', cls: 'red'}
    : statusFor(pct);

  previousFocus = document.activeElement;

  // Display the operating status and selected date.
  const operatingElement =
    document.getElementById('dialogOperatingStatus');

  operatingElement.textContent = operating.message;
  operatingElement.className =
    `operating-status ${operating.cls}`;

  document.getElementById('dialogSelectedDate').textContent =
    dateSelect.value
      ? `${formatDate(dateSelect.value)} at ${formatHour(hour)}`
      : 'No specific date selected';

  document.getElementById('dialogTitle').textContent =
    garage.name;

  document.getElementById('dialogArea').textContent =
    `${isSynthetic ? 'Simulated location' : garage.area} · ${garage.code}`;

  document.getElementById('dialogStatus').innerHTML =
    `<span class="status ${status.cls}">${status.label}</span>`;

  document.getElementById('dialogPercent').textContent =
    `${pct}%`;

  // Explain how the displayed availability was calculated.
  document.getElementById('dialogAvailabilityLabel').textContent =
    isClosed
      ? 'Availability during closure'
      : isPartial
      ? 'Estimated usable availability'
      : isSynthetic
      ? 'Simulated availability'
      : 'Typical availability';

  document.getElementById('dialogCapacity').textContent =
    `${garage.capacity} spaces`;

  // Estimate usable free spaces based on operating status.
  document.getElementById('dialogFreeSpaces').textContent =
    `${Math.round(garage.capacity * pct / 100)} spaces`;

  document.getElementById('dialogHour').textContent =
    formatHour(hour);

  document.getElementById('dialogFill').style.width =
    `${pct}%`;

  document.getElementById('dialogFill').className =
    `progress-fill ${status.cls}`;

  const fields = [
    [
      'Parking type',
      garage.parkingType === 'general'
        ? 'General parking'
        : garage.parkingType === 'permit'
        ? 'Permit parking'
        : 'Reserved parking'
    ],
    ['Payment', garage.payment === 'paid'
      ? 'Paid parking' : 'Free parking'],
    ['Location code', garage.code],
    ['Data source', isSynthetic
      ? 'Synthetic parking dataset'
      : 'UCI Parking Birmingham (2016)']
  ];

  const attributes = document.getElementById('dialogAttributes');
  attributes.replaceChildren();

  fields.forEach(([label, value]) => {
    const cell = document.createElement('div');

    const small = document.createElement('small');
    small.textContent = label;

    const strong = document.createElement('strong');
    strong.textContent = value;

    cell.append(small, strong);
    attributes.appendChild(cell);
  });

  // Preserve the original dataset averages in the hourly chart.
  document.getElementById('dialogChart').innerHTML =
    activeHourly.map(row => {
      const value = historicalAvailability(garage, row.hour);

      return `
        <div class="dialog-bar-group"
          title="${formatHour(row.hour)}: ${value}% available (${isSynthetic ? 'simulated' : 'historical'} average)">

          <span class="dialog-bar-value">
            ${row.hour === hour ? value + '%' : ''}
          </span>

          <div class="dialog-bar ${
            row.hour === hour ? 'selected' : ''
          }" style="height:${value}%"></div>

          <span class="dialog-bar-hour">
            ${row.hour % 12 || 12}${row.hour < 12 ? 'a' : 'p'}
          </span>
        </div>`;
    }).join('');

  garageDialog.showModal();
  closeDialogButton.focus();
}

// Open parking details when a garage button is selected.
garageGrid.addEventListener('click', event => {
  const button = event.target.closest('[data-garage-id]');
  if (!button) return;

  const garage = activeGarages.find(
    g => String(g.id) === button.dataset.garageId
  );

  if (garage) showGarageDetails(garage);
});

closeDialogButton.addEventListener('click', () => {
  garageDialog.close();
});

garageDialog.addEventListener('click', event => {
  // Close when clicking the backdrop, not the dialog content.
  if (event.target === garageDialog) garageDialog.close();
});

garageDialog.addEventListener('close', () => {
  previousFocus?.focus();
});
