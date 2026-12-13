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
    var shades = [
        "#eff3ff",
        "#c6dbef",
        "#9ecae1",
        "#6baed6",
        "#3182bd",
        "#08519c",
    ];
    var dashes = { solid: null, dashed: "6 6", dotted: "2 6" };

    function ringName(ring) {
        return (
            escapeHtml(ring.label) +
            (ring.psi ? ", " + escapeHtml(ring.psi) + " psi" : "")
        );
    }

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

    var view = data.map || {};
    var fit = weaponById(view.fit_weapon);
    var largest = 0;
    fit.radii.forEach(function (r) {
        if (r.radius_km_unrounded > largest) largest = r.radius_km_unrounded;
    });
    map.setView(
        centre,
        map.getBoundsZoom(
            L.latLng(centre)
                .toBounds(largest * 2000)
                .pad(0.05),
        ) + (view.zoom_in || 0),
    );

    var circles = L.featureGroup().addTo(map);

    function drawLegend(weapon) {
        if (!legend) return;
        legend.textContent = "";
        data.rings.forEach(function (ring) {
            var r = radiusFor(weapon, ring.id);
            if (!r) return;
            var item = document.createElement("span");
            var swatch = document.createElement("i");
            swatch.className =
                "tier-swatch shade-" + String(parseInt(ring.shade, 10) || 0);
            item.appendChild(swatch);
            var text =
                " " +
                ring.label +
                (ring.psi ? ", " + ring.psi + " psi" : "") +
                (ring.line !== "solid" ? ", " + ring.line + " line" : "") +
                ": " +
                r.radius_km.toFixed(1) +
                " km (" +
                r.radius_miles.toFixed(1) +
                " miles)";
            item.appendChild(document.createTextNode(text));
            legend.appendChild(item);
        });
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
            .filter(function (ring) {
                return radiusFor(weapon, ring.id);
            })
            .sort(function (a, b) {
                return (
                    radiusFor(weapon, b.id).radius_km_unrounded -
                    radiusFor(weapon, a.id).radius_km_unrounded
                );
            })
            .forEach(function (ring) {
                var r = radiusFor(weapon, ring.id);
                var colour = shades[ring.shade];
                L.circle(centre, {
                    radius: r.radius_km_unrounded * 1000,
                    color: colour,
                    weight: 3,
                    dashArray: dashes[ring.line] || null,
                    fillColor: colour,
                    fillOpacity: ring.line === "solid" ? 0.25 : 0.12,
                })
                    .bindPopup(
                        "<strong>" +
                            escapeHtml(weapon.label) +
                            "</strong><br>" +
                            ringName(ring) +
                            ", out to " +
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
    var links = document.querySelectorAll("a[data-choice]");
    for (var i = 0; i < links.length; i++) {
        links[i].addEventListener("click", function () {
            if (!select) return;
            select.value = this.getAttribute("data-choice");
            draw();
        });
    }
    draw();
})();
