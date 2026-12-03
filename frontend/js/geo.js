// Карта: Leaflet (frontend/vendor/leaflet) с подложкой OpenStreetMap и границами 15 территорий Якутска
// (data/districts.geojson: 10 официальных границ из OSM, 5 пригородов — приблизительно).
// Leaflet подгружается только на экранах с картой.
(function () {
  var Geo = window.Geo = {};
  var CENTER = [62.03, 129.72];
  var GROUP_COLOR = { cities: '#2D3A89', micro: '#0B6E99', villages: '#2E7D4F', nasleg: '#8A5A00' };
  var STATUS_COLOR = { moderation: '#374151', support: '#1F6FD1', ready: '#B7791F', voting: '#B7791F', work: '#7C5CC4', done: '#2E8B57' };
  Geo.STATUS_COLOR = STATUS_COLOR;

  var leafletPromise = null;
  Geo.leaflet = function () {
    if (window.L) return Promise.resolve(window.L);
    if (leafletPromise) return leafletPromise;
    leafletPromise = new Promise(function (resolve, reject) {
      var css = document.createElement('link');
      css.rel = 'stylesheet';
      css.href = 'vendor/leaflet/leaflet.css';
      document.head.appendChild(css);
      var s = document.createElement('script');
      s.src = 'vendor/leaflet/leaflet.js';
      s.onload = function () { resolve(window.L); };
      s.onerror = function () { leafletPromise = null; reject(new Error('leaflet')); };
      document.head.appendChild(s);
    });
    return leafletPromise;
  };

  var bordersPromise = null;
  Geo.borders = function () {
    if (!bordersPromise) {
      bordersPromise = fetch('data/districts.geojson').then(function (r) {
        if (!r.ok) throw new Error('borders');
        return r.json();
      }).catch(function (e) { bordersPromise = null; throw e; });
    }
    return bordersPromise;
  };

  // группа территории (город, микрорайоны, сёла, наслеги) — по справочнику округов
  function groupOf(code) {
    var out = 'cities';
    ((window.MOCK_DATA && window.MOCK_DATA.districts) || []).forEach(function (g) {
      g.items.forEach(function (d) { if (d.id === code) out = String(g.title || '').replace('district.', ''); });
    });
    return GROUP_COLOR[out] ? out : 'cities';
  }

  // — точка внутри многоугольника (лучевой метод; учитываются дыры) —
  function inRing(lon, lat, ring) {
    var inside = false;
    for (var i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      var xi = ring[i][0], yi = ring[i][1], xj = ring[j][0], yj = ring[j][1];
      if (((yi > lat) !== (yj > lat)) && (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi)) inside = !inside;
    }
    return inside;
  }
  function inPolygon(lon, lat, rings) {
    if (!inRing(lon, lat, rings[0])) return false;
    for (var k = 1; k < rings.length; k++) if (inRing(lon, lat, rings[k])) return false;
    return true;
  }
  // код территории, в которую попадает точка, или null (за пределами городского округа)
  Geo.districtAt = function (geojson, lat, lon) {
    var feats = (geojson && geojson.features) || [];
    for (var i = 0; i < feats.length; i++) {
      var g = feats[i].geometry;
      var polys = g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : [];
      for (var p = 0; p < polys.length; p++) if (inPolygon(lon, lat, polys[p])) return feats[i].properties.id;
    }
    return null;
  };

  // Базовая карта: подложка OSM и слой границ. opts: {zoom, borders: true|false, interactiveBorders, onBorderClick}
  Geo.map = function (el, opts) {
    opts = opts || {};
    return Promise.all([Geo.leaflet(), opts.borders === false ? null : Geo.borders()]).then(function (r) {
      var L = r[0], geojson = r[1];
      var map = L.map(el, { center: opts.center || CENTER, zoom: opts.zoom || 11, scrollWheelZoom: opts.scrollWheelZoom !== false, attributionControl: true });
      map.attributionControl.setPrefix(false);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        // OSM отдаёт плитки только запросам с адресом сайта (Referer), а nginx по умолчанию его не отправляет
        // (Referrer-Policy: same-origin): для плиток передаём только адрес сайта, без страницы и параметров
        referrerPolicy: 'strict-origin-when-cross-origin',
        attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
      }).addTo(map);
      var layer = null;
      if (geojson) {
        layer = L.geoJSON(geojson, {
          interactive: !!opts.interactiveBorders,
          style: function (f) {
            var c = GROUP_COLOR[groupOf(f.properties.id)];
            return { color: c, weight: 2, opacity: 0.85, fillColor: c, fillOpacity: 0.06, dashArray: f.properties.approx ? '6 6' : null };
          },
          onEachFeature: function (f, l) {
            if (!opts.interactiveBorders) return;
            l.bindTooltip(function () {
              return UI.esc(UI.districtName(f.properties.id)) + (f.properties.approx ? ' <small>(' + UI.esc(UI.t('map.approxShort')) + ')</small>' : '');
            }, { sticky: true });
            l.on('mouseover', function () { l.setStyle({ fillOpacity: 0.16, weight: 3 }); });
            l.on('mouseout', function () { layer.resetStyle(l); });
            if (opts.onBorderClick) l.on('click', function (e) { opts.onBorderClick(f.properties.id, e); });
          }
        }).addTo(map);
      }
      return { L: L, map: map, borders: layer, geojson: geojson };
    });
  };

  // Метка-булавка (divIcon: без картинок, цвет задаётся стилем)
  Geo.pin = function (L, color) {
    return L.divIcon({ className: 'geo-pin', html: '<span style="--pin:' + (color || '#C62828') + '"></span>', iconSize: [28, 36], iconAnchor: [14, 34], popupAnchor: [0, -30] });
  };
})();
