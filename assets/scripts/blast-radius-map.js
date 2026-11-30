(function () {
    var el = document.getElementById("blast-map");
    var dataEl = document.getElementById("blast-data");
    if (!el || !dataEl || typeof L === "undefined") return;

    var data;
    try {
        data = JSON.parse(dataEl.textContent);
    } catch (e) {
        return;
    }
    if (!data || !data.weapons || !data.rings || !data.centre) return;

    var select = document.getElementById("blast-weapon");
    var note = document.getElementById("blast-weapon-note");
    var legend = document.getElementById("blast-legend");
    var shades = ["#eff3ff", "#c6dbef", "#9ecae1", "#6baed6", "#3182bd", "#08519c"];
    var ringShade = { heavy: 5, light: 3 };

    function escapeHtml(text) {
        var div = document.createElement("div");
        div.textContent = text == null ? "" : text;
        return div.innerHTML;
    }

    function radiusFor(weapon, id) {
        for (var i = 0; i < weapon.radii.length; i++) {
            if (weapon.radii[i].ring === id) return weapon.radii[i];
        }
        return null;
    }

    function weaponById(id) {
        for (var i = 0; i < data.weapons.length; i++) {
            if (data.weapons[i].id === id) return data.weapons[i];
        }
        return data.weapons[0];
    }

    var map = L.map(el, { zoomSnap: 0.25 });
    CODMap.tiles(map);

    var centre = [data.centre.lat, data.centre.lon];
    L.marker(centre)
        .addTo(map)
        .bindPopup(
            "<strong>" +
                escapeHtml(data.centre.name) +
                "</strong><br>Centre of the rings" +
                CODMap.directions(centre[0], centre[1]),
        );

    var largest = 0;
    data.weapons.forEach(function (w) {
        w.radii.forEach(function (r) {
            if (r.radius_km_unrounded > largest) largest = r.radius_km_unrounded;
        });
    });
    map.fitBounds(L.latLng(centre).toBounds(largest * 2000).pad(0.05));

    var circles = L.featureGroup().addTo(map);

    function drawLegend(weapon) {
        if (!legend) return;
        var html = "";
        data.rings.forEach(function (ring) {
            var r = radiusFor(weapon, ring.id);
            if (!r) return;
            html +=
                '<span><i class="tier-swatch shade-' +
                ringShade[ring.id] +
                '"></i> ' +
                escapeHtml(ring.label) +
                ", " +
                ring.psi +
                " psi" +
                (ring.id === "light" ? ", dashed line" : "") +
                ": " +
                r.radius_km.toFixed(1) +
                " km (" +
                r.radius_miles.toFixed(1) +
                " miles)</span>";
        });
        legend.innerHTML = html;
    }

    function showRows(weapon) {
        var rows = document.querySelectorAll("tr[data-weapon]");
        for (var i = 0; i < rows.length; i++) {
            rows[i].hidden = rows[i].getAttribute("data-weapon") !== weapon.id;
        }
    }

    function draw() {
        var weapon = weaponById(select ? select.value : data.weapons[0].id);
        circles.clearLayers();
        data.rings
            .slice()
            .sort(function (a, b) {
                return a.psi - b.psi;
            })
            .forEach(function (ring) {
                var r = radiusFor(weapon, ring.id);
                if (!r) return;
                var colour = shades[ringShade[ring.id]];
                L.circle(centre, {
                    radius: r.radius_km_unrounded * 1000,
                    color: colour,
                    weight: 3,
                    dashArray: ring.id === "light" ? "6 6" : null,
                    fillColor: colour,
                    fillOpacity: ring.id === "light" ? 0.15 : 0.3,
                })
                    .bindPopup(
                        "<strong>" +
                            escapeHtml(weapon.label) +
                            "</strong><br>" +
                            escapeHtml(ring.label) +
                            ", " +
                            ring.psi +
                            " psi, out to " +
                            r.radius_km.toFixed(1) +
                            " km (" +
                            r.radius_miles.toFixed(1) +
                            " miles)<br>" +
                            escapeHtml(ring.summary),
                    )
                    .addTo(circles);
            });
        if (note) note.textContent = weapon.description;
        drawLegend(weapon);
        showRows(weapon);
    }

    if (select) select.addEventListener("change", draw);
    draw();
})();
