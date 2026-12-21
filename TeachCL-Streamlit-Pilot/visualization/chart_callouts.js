// Draw data-linked leaders and sector values over the responsive doughnut.
(() => {
    const radians = (degrees) => degrees * Math.PI / 180;
    const position = (center, radius, angle) => ({
        x: center.x + radius * Math.sin(radians(angle)),
        y: center.y - radius * Math.cos(radians(angle))
    });

    function rgb(color) {
        return color.slice(1).match(/.{2}/g).map(value => parseInt(value, 16));
    }

    function contrast(color) {
        const [red, green, blue] = rgb(color).map(channel => {
            channel /= 255;
            return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue < 0.23 ? "#ffffff" : "#16324a";
    }

    function fitValue(context, item, center, radius, fontFamily) {
        const start = Number(item.dataset.sliceStart);
        const end = Number(item.dataset.sliceEnd);
        const middle = (start + end) / 2;
        const percentage = item.dataset.percentage;
        const frequency = `(${item.dataset.count})`;
        const maxSize = Math.min(17, Math.max(12, Math.round(radius * 0.15)));
        const inner = radius * 0.46;

        function fits(point, width, height, rotation) {
            const cosine = Math.cos(rotation);
            const sine = Math.sin(rotation);
            return [-1, 1].every(dx => [-1, 1].every(dy => {
                const cornerX = dx * width / 2;
                const cornerY = dy * height / 2;
                const x = point.x + cornerX * cosine - cornerY * sine - center.x;
                const y = point.y + cornerX * sine + cornerY * cosine - center.y;
                const distance = Math.hypot(x, y);
                const angle = ((Math.atan2(x, -y) * 180 / Math.PI - start) % 360 + 360) % 360;
                return distance >= inner + 1 && distance <= radius - 1
                    && angle <= end - start + 0.01;
            }));
        }

        // Prefer horizontal lettering, with a slight rotation only when a narrow
        // sector cannot accommodate a horizontal value.
        const radialRotation = (((middle - 90 + 90) % 180 + 180) % 180) - 90;
        const rotations = [0, radians(Math.max(-40, Math.min(40, radialRotation)))];
        for (const rotation of rotations) {
            for (let size = maxSize; size >= 9; size--) {
                context.font = `600 ${size}px ${fontFamily}`;
                for (const lines of [[`${percentage} ${frequency}`], [percentage, frequency]]) {
                    const width = Math.max(...lines.map(line => context.measureText(line).width)) + 2;
                    const spacing = size * 1.08;
                    const height = spacing * lines.length + 2;
                    for (const fraction of [0.74, 0.79, 0.69, 0.83]) {
                        const point = position(center, radius * fraction, middle);
                        if (fits(point, width, height, rotation)) {
                            return {point, lines, size, spacing, rotation};
                        }
                    }
                }
            }
        }
        return null;
    }

    function draw(chart) {
        const ring = chart.querySelector(".compact-doughnut");
        const canvas = chart.querySelector(".compact-callout-canvas");
        if (!ring || !canvas || !chart.clientWidth || !chart.clientHeight) return;
        const context = canvas.getContext("2d");
        if (!context) return;
        const fontFamily = getComputedStyle(chart).fontFamily;
        const ringWidth = ring.getBoundingClientRect().width;
        if (!ringWidth) return;

        const items = Array.from(chart.querySelectorAll("li.has-slice"));
        // Hide the external value only when a readable value fits inside its sector.
        const layouts = items.map(item => {
            const layout = fitValue(context, item, {x: 0, y: 0}, ringWidth / 2, fontFamily);
            item.classList.toggle("value-in-ring", Boolean(layout));
            return layout;
        });

        const bounds = chart.getBoundingClientRect();
        const ringBounds = ring.getBoundingClientRect();
        const center = {
            x: ringBounds.left + ringBounds.width / 2 - bounds.left,
            y: ringBounds.top + ringBounds.height / 2 - bounds.top
        };
        const radius = ringBounds.width / 2;
        const dpr = window.devicePixelRatio || 1;
        const pixelWidth = Math.round(bounds.width * dpr);
        const pixelHeight = Math.round(bounds.height * dpr);
        if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
        if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
        context.setTransform(dpr, 0, 0, dpr, 0, 0);
        context.clearRect(0, 0, bounds.width, bounds.height);
        context.lineJoin = "round";
        context.lineCap = "round";
        context.lineWidth = 1.4;

        if (items.length > 1) {
            context.strokeStyle = "#ffffff";
            context.lineWidth = 1.5;
            items.forEach(item => {
                const angle = Number(item.dataset.sliceStart);
                const inner = position(center, radius * 0.46, angle);
                const outer = position(center, radius, angle);
                context.beginPath();
                context.moveTo(inner.x, inner.y);
                context.lineTo(outer.x, outer.y);
                context.stroke();
            });
        }
        context.lineWidth = 1.4;

        items.forEach((item, index) => {
            const color = item.dataset.color;
            const leaderColor = `rgb(${rgb(color).map(channel => Math.round(channel * 0.72)).join(",")})`;
            const side = item.closest(".chart-labels-left") ? -1 : 1;
            const label = item.querySelector(".chart-label").getBoundingClientRect();
            const target = {
                x: (side < 0 ? label.right : label.left) - bounds.left,
                y: (label.top + label.bottom) / 2 - bounds.top
            };
            const ringEdge = center.x + side * (radius + 2);
            const elbow = ringEdge + (target.x - ringEdge) * 0.55;
            // Choose a point within the correct sector near the target label.
            const start = Number(item.dataset.sliceStart);
            const end = Number(item.dataset.sliceEnd);
            const middle = (start + end) / 2;
            const direction = Math.atan2(target.x - center.x, center.y - target.y) * 180 / Math.PI;
            const nearMiddle = direction + 360 * Math.round((middle - direction) / 360);
            const inset = Math.min(3, (end - start) / 4);
            const anchorAngle = Math.max(start + inset, Math.min(end - inset, nearMiddle));
            const anchor = position(center, radius * 0.96, anchorAngle);

            context.strokeStyle = leaderColor;
            context.beginPath();
            context.moveTo(anchor.x, anchor.y);
            context.lineTo(elbow, target.y);
            context.lineTo(target.x, target.y);
            context.stroke();
            context.fillStyle = leaderColor;
            context.beginPath();
            context.arc(anchor.x, anchor.y, 3.1, 0, Math.PI * 2);
            context.fill();

            const layout = layouts[index];
            if (!layout) return;
            const point = {
                x: center.x + layout.point.x,
                y: center.y + layout.point.y
            };
            context.save();
            context.translate(point.x, point.y);
            context.rotate(layout.rotation);
            context.font = `600 ${layout.size}px ${fontFamily}`;
            context.fillStyle = contrast(color);
            context.textAlign = "center";
            context.textBaseline = "middle";
            layout.lines.forEach((line, lineIndex) => {
                context.fillText(
                    line,
                    0,
                    (lineIndex - (layout.lines.length - 1) / 2) * layout.spacing
                );
            });
            context.restore();
        });
    }

    document.querySelectorAll(".compact-chart").forEach(chart => {
        chart.teachclCalloutObserver?.disconnect();
        let frame = 0;
        const schedule = () => {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(() => draw(chart));
        };
        if (typeof ResizeObserver !== "undefined") {
            chart.teachclCalloutObserver = new ResizeObserver(schedule);
            chart.teachclCalloutObserver.observe(chart);
        }
        schedule();
    });
})();
