(() => {
    const canvas = document.getElementById('weight-chart');
    const context = canvas.getContext('2d');
    if (!context) return;
    const points = JSON.parse(document.getElementById('weight-chart-points').textContent);
    const first = points[0];
    const last = points.at(-1);
    const weights = points.map(point => point.weight);
    const minimum = weights.reduce((lowest, weight) => Math.min(lowest, weight));
    const maximum = weights.reduce((highest, weight) => Math.max(highest, weight));
    const padding = Math.max((maximum - minimum) * 0.1, 0.1);
    const floor = Math.max(0, minimum - padding);
    const ceiling = maximum + padding;
    const formatter = new Intl.NumberFormat(document.documentElement.lang, {maximumFractionDigits: 2});

    function draw() {
        const {width, height} = canvas.getBoundingClientRect();
        if (width < 100 || height < 40) return;
        const ratio = window.devicePixelRatio || 1;
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
        context.scale(ratio, ratio);

        const styles = getComputedStyle(canvas);
        const axisColor = styles.color;
        context.font = '12px system-ui';
        const axisLabel = value => formatter.format(value) + ' ' + canvas.dataset.unit;
        const left = Math.max(context.measureText(axisLabel(ceiling)).width, context.measureText(axisLabel(floor)).width) + 12;
        const right = width - 8;
        const top = 12;
        const bottom = height - 28;
        const x = days => left + days * (right - left) / last.days;
        const y = value => bottom - (value - floor) * (bottom - top) / (ceiling - floor);

        context.fillStyle = axisColor;
        context.strokeStyle = axisColor;
        context.textBaseline = 'middle';
        for (const value of [ceiling, (floor + ceiling) / 2, floor]) {
            context.fillText(axisLabel(value), 0, y(value));
            context.globalAlpha = 0.18;
            context.beginPath();
            context.moveTo(left, y(value));
            context.lineTo(right, y(value));
            context.stroke();
            context.globalAlpha = 1;
        }
        context.fillText(first.date, left, height - 12);
        context.textAlign = 'right';
        context.fillText(last.date, right, height - 12);

        const lineColor = styles.getPropertyValue('--primary').trim() || axisColor;
        context.strokeStyle = lineColor;
        context.fillStyle = lineColor;
        context.lineWidth = 2;
        context.beginPath();
        context.moveTo(x(first.days), y(first.weight));
        for (const point of points.slice(1)) context.lineTo(x(point.days), y(point.weight));
        context.stroke();
        for (const point of points) {
            context.beginPath();
            context.arc(x(point.days), y(point.weight), 3, 0, Math.PI * 2);
            context.fill();
        }
    }

    new ResizeObserver(draw).observe(canvas);
    new MutationObserver(draw).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
})();
