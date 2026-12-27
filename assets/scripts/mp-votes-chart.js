(function () {
    var el = document.getElementById("mp-votes-data");
    var canvas = document.getElementById("mp-votes-chart");
    if (!el || !canvas || typeof Chart === "undefined") return;

    var data;
    try {
        data = JSON.parse(el.textContent);
    } catch (e) {
        return;
    }
    if (!data.years || !data.years.length) return;

    function series(label, key) {
        return { label: label, data: data.years.map(function (y) { return y[key]; }) };
    }

    new Chart(canvas, {
        type: "bar",
        data: {
            labels: data.years.map(function (y) { return y.year; }),
            datasets: [series(data.name, "pct"), series(data.party + " MPs", "party_pct"), series("All MPs", "all_pct")],
        },
        options: {
            responsive: true,
            interaction: { mode: "index", intersect: false },
            plugins: {
                tooltip: { callbacks: { label: function (ctx) { return ctx.dataset.label + ": " + ctx.parsed.y.toFixed(1) + "%"; } } },
            },
            scales: { y: { min: 0, max: 100, ticks: { callback: function (v) { return v + "%"; } } } },
        },
    });
})();
