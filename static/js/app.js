document.addEventListener('DOMContentLoaded', function () {
  const navbarToggler = document.querySelector('.navbar-toggler');
  const navbarMenu = document.getElementById('mainNav');
  if (navbarToggler && navbarMenu) {
    navbarToggler.addEventListener('click', function () {
      if (window.bootstrap) return;
      const isOpen = navbarMenu.classList.toggle('show');
      navbarToggler.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
    });
  }
  document.querySelectorAll('[data-bs-dismiss="alert"]').forEach(button => {
    if (window.bootstrap) return;
    button.addEventListener('click', function () {
      const alert = button.closest('.alert');
      if (alert) alert.remove();
    });
  });

  const mapElement = document.getElementById('complaint-map');
  if (mapElement && !window.L) {
    mapElement.textContent = 'The map library could not be loaded. Enter the location details above; map coordinates are optional.';
    mapElement.style.display = 'grid';
    mapElement.style.placeItems = 'center';
    mapElement.style.padding = '20px';
    mapElement.style.color = '#6b7888';
  }
  if (mapElement && window.L) {
    const latField = document.getElementById('latitude');
    const lonField = document.getElementById('longitude');
    const coordinateText = document.getElementById('map-coordinates');
    const initialLat = Number(latField.value);
    const initialLon = Number(lonField.value);
    const hasInitial = latField.value !== '' && lonField.value !== '';
    const map = L.map(mapElement).setView(hasInitial ? [initialLat, initialLon] : [20.5937, 78.9629], hasInitial ? 14 : 4);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
    let marker = hasInitial ? L.marker([initialLat, initialLon]).addTo(map) : null;
    function selectPoint(latlng) {
      latField.value = latlng.lat.toFixed(6);
      lonField.value = latlng.lng.toFixed(6);
      if (marker) marker.setLatLng(latlng);
      else marker = L.marker(latlng).addTo(map);
      coordinateText.textContent = 'Selected coordinates: ' + latField.value + ', ' + lonField.value;
    }
    if (hasInitial) selectPoint({lat: initialLat, lng: initialLon});
    map.on('click', event => selectPoint(event.latlng));
    document.getElementById('locate-me').addEventListener('click', function () {
      if (!navigator.geolocation) {
        coordinateText.textContent = 'Location services are not available in this browser. You can still select a point on the map.';
        return;
      }
      this.disabled = true;
      navigator.geolocation.getCurrentPosition(
        position => {
          const point = {lat: position.coords.latitude, lng: position.coords.longitude};
          map.setView(point, 16);
          selectPoint(point);
          this.disabled = false;
        },
        error => {
          coordinateText.textContent = error.code === 1
            ? 'Location permission was denied. Allow location access or select a point on the map.'
            : 'Could not determine your location. You can still select a point on the map.';
          this.disabled = false;
        },
        {enableHighAccuracy: true, timeout: 10000}
      );
    });
  }

  const imageInput = document.getElementById('images');
  const previewArea = document.getElementById('image-previews');
  if (imageInput && previewArea) {
    imageInput.addEventListener('change', function () {
      previewArea.replaceChildren();
      const files = Array.from(this.files);
      if (files.length > 4) {
        alert('Choose no more than four images.');
        this.value = '';
        return;
      }
      if (files.some(file => !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024)) {
        alert('Each image must be JPG, PNG, or WebP and no larger than 5 MB.');
        this.value = '';
        return;
      }
      files.forEach(file => {
        const tile = document.createElement('div');
        tile.className = 'preview-tile';
        const image = document.createElement('img');
        image.alt = file.name;
        image.src = URL.createObjectURL(file);
        image.onload = () => URL.revokeObjectURL(image.src);
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.setAttribute('aria-label', 'Remove ' + file.name);
        remove.innerHTML = '&times;';
        remove.addEventListener('click', function () {
          const transfer = new DataTransfer();
          Array.from(imageInput.files).forEach(current => {
            if (current !== file) transfer.items.add(current);
          });
          imageInput.files = transfer.files;
          tile.remove();
        });
        tile.append(image, remove);
        previewArea.append(tile);
      });
    });
  }

  document.querySelectorAll('[data-confirm]').forEach(button => {
    button.addEventListener('click', event => {
      if (!window.confirm(button.dataset.confirm)) event.preventDefault();
    });
  });

  const data = window.dashboardData;
  if (data && window.Chart) {
    const palette = ['#3677b8', '#e3a73e', '#665db0', '#2691b2', '#32946b', '#c75a5a'];
    const statusCanvas = document.getElementById('statusChart');
    const categoryCanvas = document.getElementById('categoryChart');
    if (statusCanvas) {
      new Chart(statusCanvas, {
        type: 'bar',
        data: {labels: data.statuses, datasets: [{label: 'Complaints', data: data.statuses.map(s => data.counts[s] || 0), backgroundColor: palette, borderRadius: 5, maxBarThickness: 42}]},
        options: {responsive: true, maintainAspectRatio: false, plugins: {legend: {display: false}}, scales: {y: {beginAtZero: true, ticks: {precision: 0}}, x: {grid: {display: false}}}}
      });
    }
    if (categoryCanvas) {
      new Chart(categoryCanvas, {
        type: 'doughnut',
        data: {labels: data.categories, datasets: [{data: data.categoryValues, backgroundColor: palette, borderWidth: 2, borderColor: '#fff'}]},
        options: {responsive: true, maintainAspectRatio: false, cutout: '62%', plugins: {legend: {position: 'bottom', labels: {boxWidth: 10, padding: 12, font: {size: 10}}}}}
      });
    }
  } else if (window.dashboardData) {
    document.querySelectorAll('.chart-wrap').forEach(wrap => {
      wrap.innerHTML = '<p class="muted text-center mt-4" role="status">Charts are temporarily unavailable because the chart library could not load.</p>';
    });
  }
});
