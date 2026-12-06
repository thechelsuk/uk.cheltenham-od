(function () {
    var canvas = document.getElementById("station-usage-chart");
    var dataEl = document.getElementById("station-usage-data");
    if (!canvas || !dataEl || typeof Chart === "undefined") return;

    var years = [];
    try {
        years = JSON.parse(dataEl.textContent) || [];
    } catch (e) {
        return;
    }
    if (!years.length) return;

    function number(v) { return Math.round(v).toLocaleString("en-GB"); }

    new Chart(canvas, {
        type: "bar",
        data: {
            labels: years.map(function (y) { return y.year; }),
            datasets: [
                { label: "Entries and exits", data: years.map(function (y) { return y.entries_exits; }) },
            ],
        },
        options: {
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function (ctx) {
                            return ctx.parsed.y == null ? "No estimate" : ctx.dataset.label + ": " + number(ctx.parsed.y);
                        },
                    },
                },
            },
            scales: {
                x: { ticks: { maxTicksLimit: 15 } },
                y: {
                    beginAtZero: true,
                    title: { display: true, text: "Entries and exits" },
                    ticks: { callback: function (v) { return number(v); } },
                },
            },
        },
    });
})();
