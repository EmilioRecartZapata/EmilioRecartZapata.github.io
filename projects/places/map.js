/* Places — heat map, type breakdown and an animated trail.
   Data: places.json, produced by ingest.py. */
(function () {
  "use strict";

  // Sequential red ramp: one hue, monotone lightness.
  var HEAT = {
    0.00: "#fbcdbd", 0.30: "#f7a98f", 0.50: "#ef7f5e",
    0.70: "#e05336", 0.85: "#bd3418", 1.00: "#8f2510"
  };
  var INK = "#bd3418";          // marks and trail
  var PAPER = "#fcfbf9";
  var JOURNEY_ZOOM = 14;        // the closest the camera will go
  var JUMP_KM = 40;             // past this, fly rather than pan
  var LOOK_BACK = 4, LOOK_AHEAD = 10;  // points the camera frames around the head
  var PLAY_SECONDS = 70;        // how long a full playthrough should take
  var TAIL = 110;               // steps drawn at full strength behind the head
  var BAR_HEADROOM = 1.13;      // room at the end of the longest bar for its value
  var FLOOR_MIN = 10;           // a visit with no measured dwell still counts

  var KIND_LABEL = {
    restaurant: "Restaurant", cafe: "Café", bar: "Bar", bakery: "Bakery",
    theatre: "Theatre", museum: "Museum", cinema: "Cinema", gallery: "Gallery",
    library: "Library", music: "Music venue", park: "Park", beach: "Beach",
    trail: "Trail", viewpoint: "Viewpoint", sport: "Sports ground",
    plaza: "Plaza", monument: "Landmark", government: "Civic building",
    university: "University", lab: "Lab", school: "School",
    airport: "Airport", station: "Station", hotel: "Hotel",
    shop: "Shop", market: "Market", gym: "Gym", clinic: "Health",
    bank: "Bank", fuel: "Fuel", other: "Unmarked spot"
  };
  var DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  var map, heatLayer, pointLayer, trailLine, headMarker;
  var data = null, all = [], track = [];
  var state = { groups: new Set(), mode: "heat", level: "kind" };
  var play = { on: false, i: 0, timer: null };

  var el = {};
  ["map", "groups", "stats", "bars", "legend", "empty", "tip", "table",
   "player", "scrub", "playbtn", "clock", "hours", "barhead"].forEach(function (id) {
    el[id] = document.getElementById("pl-" + id);
  });

  function label(kind) { return KIND_LABEL[kind] || kind; }

  // A place with no name is described by what it is, never by an address.
  function title(p) {
    return p.name || label(p.kind) + (p.city ? " in " + p.city : "");
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function visible() {
    return all.filter(function (p) {
      return !state.groups.size || state.groups.has(p.group);
    });
  }

  // ── Tooltip ─────────────────────────────────────────────────────────────
  function showTip(html, x, y) {
    el.tip.innerHTML = html;
    el.tip.hidden = false;
    var box = el.tip.getBoundingClientRect();
    el.tip.style.left = Math.min(Math.max(8, x - box.width / 2), window.innerWidth - box.width - 8) + "px";
    el.tip.style.top = Math.max(8, y - box.height - 14) + "px";
  }
  function hideTip() { if (el.tip) el.tip.hidden = true; }

  // ── Map ─────────────────────────────────────────────────────────────────
  function buildMap() {
    map = L.map(el.map, { scrollWheelZoom: false, zoomControl: true, worldCopyJump: true });
    // Esri's light gray canvas carries no street names or place labels, which is
    // the point: the shape of the movement should read, not the street grid.
    L.tileLayer(
      "https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      { attribution: "Tiles &copy; Esri", maxZoom: 16 }
    ).addTo(map);
    map.on("click", hideTip);
    el.map.addEventListener("click", function () { map.scrollWheelZoom.enable(); });
    map.on("mouseout", function () { map.scrollWheelZoom.disable(); });
  }

  function clearLayers() {
    [heatLayer, pointLayer, trailLine, headMarker].forEach(function (layer) {
      if (layer) map.removeLayer(layer);
    });
    heatLayer = pointLayer = trailLine = headMarker = null;
  }

  function draw(keepView) {
    var rows = visible();
    clearLayers();
    el.empty.hidden = rows.length > 0;
    el.legend.hidden = state.mode !== "heat" || !rows.length;
    el.player.hidden = state.mode !== "journey";
    if (state.mode !== "journey") stopPlay();

    if (rows.length) {
      var maxVisits = rows.reduce(function (m, p) { return Math.max(m, p.visits || 1); }, 1);
      // Weight by time spent, not by trips taken: a supermarket visited weekly
      // should not outrank the place an afternoon actually happened in. Two
      // thirds of the points carry no measured dwell, so each gets a floor of
      // ten minutes — a token for "I was here" — and sqrt pulls the long tail
      // back into range. The notebooks derive the same weight the same way.
      var maxW = 0;
      rows.forEach(function (p) {
        p._w = Math.sqrt(Math.max((p.hours || 0) * 60, FLOOR_MIN));
        if (p._w > maxW) maxW = p._w;
      });

      if (state.mode === "heat") {
        heatLayer = L.heatLayer(rows.map(function (p) {
          return [p.lat, p.lng, 0.25 + 0.75 * (p._w / maxW)];
        }), { radius: 16, blur: 20, minOpacity: 0.28, maxZoom: 14, gradient: HEAT }).addTo(map);
      }

      if (state.mode !== "journey") {
        pointLayer = L.layerGroup(rows.map(function (p) {
          return marker(p, state.mode === "heat" ? 3.5 : 4 + 5 * Math.sqrt((p.visits || 1) / maxVisits),
                        state.mode === "heat" ? 0.55 : 0.88);
        })).addTo(map);
      } else {
        drawJourney();
      }

      if (!keepView) {
        if (state.mode === "journey" && track.length) {
          // The trail is mostly intra-city movement; the country-wide extent
          // renders it as a squiggle a few pixels across.
          var v0 = journeyView(play.i);
          if (v0) map.setView(v0.center, v0.zoom);
        } else {
          map.fitBounds(L.latLngBounds(rows.map(function (p) { return [p.lat, p.lng]; })).pad(0.12),
                        { maxZoom: 12 });
        }
      }
    }

    drawStats(rows);
    drawBars(rows);
    drawTable(rows);
  }

  function marker(p, radius, opacity) {
    var m = L.circleMarker([p.lat, p.lng], {
      radius: radius, color: PAPER, weight: 1.5,
      fillColor: INK, fillOpacity: opacity
    });
    var html = "<strong>" + esc(title(p)) + "</strong><span class=\"pl-tip-meta\">" +
      esc(label(p.kind)) + (p.city ? " · " + esc(p.city) : "") +
      (p.visits > 1 ? " · " + p.visits + " visits" : "") +
      (p.hours ? " · " + p.hours + " h" : "") + "</span>";
    m.on("mouseover", function (ev) { m.setStyle({ weight: 3 }); showTip(html, ev.originalEvent.clientX, ev.originalEvent.clientY); });
    m.on("mouseout", function () { m.setStyle({ weight: 1.5 }); hideTip(); });
    m.on("click", function (ev) { showTip(html, ev.originalEvent.clientX, ev.originalEvent.clientY); });
    return m;
  }

  // ── Journey: the trail drawn in time order ──────────────────────────────
  function drawJourney() {
    var upto = track.slice(0, Math.max(1, play.i + 1));
    var pts = upto.map(function (s) { return [s.lat, s.lng]; });

    // Drawn at one strength, a year of stops is a scribble: every long leg
    // already travelled streaks across the frame and competes with the head.
    // The whole path stays as a ghost for context; only the recent tail is
    // drawn strongly, which is what carries the sense of motion.
    var cut = Math.max(0, pts.length - TAIL);
    trailLine = L.layerGroup([
      L.polyline(pts.slice(0, cut + 1), {
        color: INK, weight: 1.5, opacity: 0.16, lineJoin: "round", lineCap: "round"
      }),
      L.polyline(pts.slice(cut), {
        color: INK, weight: 2.5, opacity: 0.8, lineJoin: "round", lineCap: "round"
      })
    ]).addTo(map);

    var head = upto[upto.length - 1];
    headMarker = L.circleMarker([head.lat, head.lng], {
      radius: 7, color: PAPER, weight: 3, fillColor: INK, fillOpacity: 1,
      className: "pl-head"
    }).addTo(map);

    el.clock.textContent = fmtDate(head.t) + " · " + esc(title(head));
    el.scrub.value = String(play.i);
  }

  function distKm(a, b) {
    var R = 6371, toRad = Math.PI / 180;
    var dLat = (b.lat - a.lat) * toRad, dLng = (b.lng - a.lng) * toRad;
    var h = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(a.lat * toRad) * Math.cos(b.lat * toRad) *
            Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.sqrt(h));
  }

  function fmtDate(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return iso.slice(0, 10);
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  }

  // Frame the points around the head rather than the head alone. Inside a city
  // that window spans a kilometre and the camera closes to street level; the
  // moment the trail crosses to another city it spans hundreds, and the camera
  // pulls back far enough to show the crossing. No list of cities needed.
  function journeyView(i) {
    var win = track.slice(Math.max(0, i - LOOK_BACK), Math.min(track.length, i + LOOK_AHEAD + 1));
    if (!win.length) return null;
    var b = L.latLngBounds(win.map(function (s) { return [s.lat, s.lng]; })).pad(0.3);
    return { center: b.getCenter(), zoom: Math.min(JOURNEY_ZOOM, map.getBoundsZoom(b)) };
  }

  function stepJourney() {
    if (trailLine) { map.removeLayer(trailLine); trailLine = null; }
    if (headMarker) { map.removeLayer(headMarker); headMarker = null; }
    drawJourney();
    var head = track[play.i], prev = track[play.i - 1];
    if (!head) return;
    var view = journeyView(play.i);
    if (!view) return;
    var far = prev && distKm(prev, head) > JUMP_KM;
    var offFrame = !map.getBounds().pad(-0.15).contains([head.lat, head.lng]);
    var reZoom = Math.abs(map.getZoom() - view.zoom) >= 1;
    if (far) {
      map.flyTo(view.center, view.zoom, { duration: 1.1 });
    } else if (offFrame || reZoom) {
      map.flyTo(view.center, view.zoom, { duration: 0.6 });
    }
  }

  function startPlay() {
    if (play.i >= track.length - 1) play.i = 0;
    play.on = true;
    el.playbtn.textContent = "Pause";
    el.playbtn.setAttribute("aria-label", "Pause the trail");
    // A thousand steps at a fixed 320 ms is six minutes of film. The tick is
    // derived from the step count so a playthrough always lands near a minute.
    var tick = Math.max(45, Math.round(PLAY_SECONDS * 1000 / Math.max(1, track.length)));
    play.timer = setInterval(function () {
      if (play.i >= track.length - 1) { stopPlay(); return; }
      play.i += 1;
      stepJourney();
    }, tick);
  }

  function stopPlay() {
    play.on = false;
    if (play.timer) { clearInterval(play.timer); play.timer = null; }
    if (el.playbtn) {
      el.playbtn.textContent = "Play";
      el.playbtn.setAttribute("aria-label", "Play the trail");
    }
  }

  // ── Stats ───────────────────────────────────────────────────────────────
  function drawStats(rows) {
    var cities = new Set(), visits = 0, hours = 0;
    rows.forEach(function (p) {
      if (p.city) cities.add(p.city);
      visits += p.visits || 1;
      hours += p.hours || 0;
    });
    var items = [
      [rows.length, rows.length === 1 ? "place" : "places"],
      [visits, visits === 1 ? "visit" : "visits"],
      [Math.round(hours), "hours logged"],
      [cities.size, cities.size === 1 ? "city" : "cities"]
    ];
    el.stats.innerHTML = items.map(function (it) {
      return '<div class="pl-stat"><span class="pl-num">' + it[0] +
        '</span><span class="pl-lab">' + it[1] + "</span></div>";
    }).join("");
  }

  // ── Bars: what kind of place ────────────────────────────────────────────
  function drawBars(rows) {
    var key = state.level === "group" ? "group" : "kind";
    var counts = {};
    rows.forEach(function (p) { counts[p[key]] = (counts[p[key]] || 0) + 1; });
    var entries = Object.keys(counts).map(function (k) {
      return { name: key === "group" ? k : label(k), n: counts[k] };
    }).sort(function (a, b) { return b.n - a.n || a.name.localeCompare(b.name); });

    if (!entries.length) { el.bars.innerHTML = '<p class="pl-empty-inline">Nothing to count.</p>'; return; }
    var max = entries[0].n;
    el.bars.innerHTML = entries.map(function (e) {
      return '<div class="pl-bar" tabindex="0" data-n="' + e.n + '" data-name="' + esc(e.name) + '">' +
        '<span class="pl-bar-name">' + esc(e.name) + "</span>" +
        '<span class="pl-bar-track"><span class="pl-bar-fill" style="width:' +
        // The value is drawn at the end of its own bar, so the longest bar has
        // to stop short of the track or its number is pushed off the edge.
        // Every bar is scaled by the same factor, so the comparison is intact.
        ((e.n / (max * BAR_HEADROOM)) * 100).toFixed(1) + '%"></span>' +
        '<span class="pl-bar-val">' + e.n + "</span></span></div>";
    }).join("");

    Array.prototype.forEach.call(el.bars.querySelectorAll(".pl-bar"), function (node) {
      function tip(ev) {
        var box = node.getBoundingClientRect(), n = node.getAttribute("data-n");
        showTip("<strong>" + node.getAttribute("data-name") + '</strong><span class="pl-tip-meta">' +
          n + (n === "1" ? " place" : " places") + "</span>",
          ev && ev.clientX ? ev.clientX : box.left + box.width / 2, box.top);
      }
      node.addEventListener("mouseenter", tip);
      node.addEventListener("focus", tip);
      node.addEventListener("mouseleave", hideTip);
      node.addEventListener("blur", hideTip);
    });
  }

  // ── Hour-of-day columns ─────────────────────────────────────────────────
  function drawHours() {
    var byHour = new Array(24).fill(0), byDow = new Array(7).fill(0);
    (data.rhythm || []).forEach(function (c) {
      byHour[c.hour] += c.n;
      byDow[c.dow] += c.n;
    });
    var maxH = Math.max.apply(null, byHour) || 1;
    var maxD = Math.max.apply(null, byDow) || 1;

    var cols = byHour.map(function (n, h) {
      return '<div class="pl-col" tabindex="0" data-tip="' + n +
        (n === 1 ? " arrival" : " arrivals") + ' between ' + h + ':00 and ' + (h + 1) + ':00">' +
        '<span class="pl-col-fill" style="height:' + ((n / maxH) * 100).toFixed(1) + '%"></span></div>';
    }).join("");

    var days = byDow.map(function (n, d) {
      return '<div class="pl-day" tabindex="0" data-tip="' + n +
        (n === 1 ? " arrival" : " arrivals") + ' on ' + DOW[d] + 'day">' +
        '<span class="pl-day-fill" style="width:' + ((n / (maxD * BAR_HEADROOM)) * 100).toFixed(1) + '%"></span>' +
        '<span class="pl-day-name">' + DOW[d] + "</span></div>";
    }).join("");

    el.hours.innerHTML =
      '<div class="pl-when">' +
        '<div class="pl-when-block"><h3>By hour of day</h3>' +
          '<div class="pl-cols">' + cols + "</div>" +
          '<div class="pl-axis"><span>00</span><span>06</span><span>12</span><span>18</span><span>23</span></div>' +
        "</div>" +
        '<div class="pl-when-block"><h3>By day of week</h3>' +
          '<div class="pl-days">' + days + "</div>" +
        "</div>" +
      "</div>";

    Array.prototype.forEach.call(el.hours.querySelectorAll("[data-tip]"), function (node) {
      function tip(ev) {
        var box = node.getBoundingClientRect();
        showTip("<strong>" + esc(node.getAttribute("data-tip")) + "</strong>",
          ev && ev.clientX ? ev.clientX : box.left + box.width / 2, box.top);
      }
      node.addEventListener("mouseenter", tip);
      node.addEventListener("focus", tip);
      node.addEventListener("mouseleave", hideTip);
      node.addEventListener("blur", hideTip);
    });
  }

  // ── Table view ──────────────────────────────────────────────────────────
  function drawTable(rows) {
    el.table.querySelector("tbody").innerHTML = rows.map(function (p) {
      return "<tr><td>" + esc(title(p)) + "</td><td>" + esc(label(p.kind)) +
        "</td><td>" + esc(p.city || "—") + "</td><td class=\"num\">" + (p.visits || 1) +
        "</td><td class=\"num\">" + (p.hours || 0) + "</td></tr>";
    }).join("");
  }

  // ── Controls ────────────────────────────────────────────────────────────
  function buildControls() {
    data.groups.forEach(function (g) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "pl-chip";
      b.textContent = g;
      b.setAttribute("aria-pressed", "false");
      b.addEventListener("click", function () {
        if (state.groups.has(g)) state.groups.delete(g); else state.groups.add(g);
        b.classList.toggle("is-on", state.groups.has(g));
        b.setAttribute("aria-pressed", state.groups.has(g) ? "true" : "false");
        draw();
      });
      el.groups.appendChild(b);
    });

    bindToggle(".pl-controls .pl-toggle", "mode", "data-mode");
    bindToggle(".pl-toggle-sm", "level", "data-level");

    el.scrub.max = String(Math.max(0, track.length - 1));
    el.scrub.addEventListener("input", function () {
      stopPlay();
      play.i = Number(el.scrub.value);
      stepJourney();
    });
    el.playbtn.addEventListener("click", function () {
      if (play.on) stopPlay(); else startPlay();
    });
  }

  function bindToggle(selector, field, attr) {
    var wrap = document.querySelector(selector);
    if (!wrap) return;
    Array.prototype.forEach.call(wrap.querySelectorAll("button"), function (b) {
      b.addEventListener("click", function () {
        state[field] = b.getAttribute(attr);
        Array.prototype.forEach.call(wrap.querySelectorAll("button"), function (o) {
          var on = o === b;
          o.classList.toggle("is-on", on);
          o.setAttribute("aria-checked", on ? "true" : "false");
        });
        if (field === "mode") play.i = 0;
        draw(field === "level");
      });
    });
  }

  // ── Boot ────────────────────────────────────────────────────────────────
  function fail(msg) {
    el.map.innerHTML = '<p class="pl-empty-inline">' + esc(msg) + "</p>";
    if (el.legend) el.legend.hidden = true;
    if (el.player) el.player.hidden = true;
  }

  if (!el.map) return;
  if (typeof L === "undefined") { fail("The map library did not load."); return; }

  fetch("places.json", { cache: "no-cache" })
    .then(function (r) {
      if (!r.ok) throw new Error("places.json returned " + r.status);
      return r.json();
    })
    .then(function (doc) {
      data = doc;
      all = (doc.places || []).filter(function (p) {
        return typeof p.lat === "number" && typeof p.lng === "number";
      });
      track = doc.track || [];
      if (!all.length) { fail("No places in the export."); return; }
      buildMap();
      buildControls();
      draw();
      drawHours();
      window.addEventListener("scroll", hideTip, { passive: true });
    })
    .catch(function (err) {
      fail("Could not load the data.");
      if (window.console) console.error(err);
    });
})();
