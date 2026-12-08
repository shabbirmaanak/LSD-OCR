/**
 * Mobile Capture flow: take a phone-camera photo of a manuscript page,
 * auto-deskew it (projection-profile skew search) and auto-crop it
 * (content bounding box with a draggable manual override), then queue it
 * for OCR. The queue compiles into one multi-page document via the
 * existing /api/compile-captured-pages endpoint.
 */

document.addEventListener('DOMContentLoaded', () => {
    const screenCapture = document.getElementById('screen-capture');
    const screenCrop = document.getElementById('screen-crop');
    const btnCapture = document.getElementById('btn-capture');
    const cameraInput = document.getElementById('camera-input');
    const cropImage = document.getElementById('crop-image');
    const cropStage = document.getElementById('crop-stage');
    const cropRectBox = document.getElementById('crop-rect-box');
    const cropProcessingText = document.getElementById('crop-processing-text');
    const btnRetake = document.getElementById('btn-retake');
    const btnConfirmCrop = document.getElementById('btn-confirm-crop');
    const queueStripWrap = document.getElementById('queue-strip-wrap');
    const queueStrip = document.getElementById('queue-strip');
    const queueCountBadge = document.getElementById('queue-count-badge');
    const compilePanel = document.getElementById('compile-panel');
    const btnCompile = document.getElementById('btn-compile');
    const compileStatus = document.getElementById('compile-status');
    const compileTitle = document.getElementById('compile-title');
    const compilePreset = document.getElementById('compile-preset');

    const handles = {
        tl: document.getElementById('crop-handle-tl'),
        tr: document.getElementById('crop-handle-tr'),
        bl: document.getElementById('crop-handle-bl'),
        br: document.getElementById('crop-handle-br')
    };

    let queue = []; // { id, blob, thumbUrl }
    let nextId = 1;

    // Deskewed full-resolution canvas awaiting crop confirmation
    let pendingDeskewedCanvas = null;
    // Crop rect in DISPLAYED image pixel coordinates (not full-res)
    let cropRect = { x: 0, y: 0, w: 0, h: 0 };
    let displayScale = 1; // displayedPixels * displayScale = fullResPixels

    // ---------- Image loading ----------

    function loadImageFromFile(file) {
        return new Promise((resolve, reject) => {
            const img = new Image();
            const url = URL.createObjectURL(file);
            img.onload = () => {
                URL.revokeObjectURL(url);
                resolve(img);
            };
            img.onerror = (e) => {
                URL.revokeObjectURL(url);
                reject(e);
            };
            img.src = url;
        });
    }

    function imageToCanvas(img) {
        const canvas = document.createElement('canvas');
        canvas.width = img.naturalWidth || img.width;
        canvas.height = img.naturalHeight || img.height;
        canvas.getContext('2d').drawImage(img, 0, 0);
        return canvas;
    }

    // ---------- Deskew (projection-profile skew search) ----------

    function rotateCanvasSameSize(srcCanvas, angleDeg) {
        const rad = (angleDeg * Math.PI) / 180;
        const out = document.createElement('canvas');
        out.width = srcCanvas.width;
        out.height = srcCanvas.height;
        const ctx = out.getContext('2d');
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, out.width, out.height);
        ctx.translate(out.width / 2, out.height / 2);
        ctx.rotate(rad);
        ctx.drawImage(srcCanvas, -srcCanvas.width / 2, -srcCanvas.height / 2);
        return out;
    }

    function rotateCanvasExpand(srcCanvas, angleDeg) {
        const rad = (angleDeg * Math.PI) / 180;
        const w = srcCanvas.width, h = srcCanvas.height;
        const newW = Math.round(Math.abs(w * Math.cos(rad)) + Math.abs(h * Math.sin(rad)));
        const newH = Math.round(Math.abs(w * Math.sin(rad)) + Math.abs(h * Math.cos(rad)));
        const out = document.createElement('canvas');
        out.width = newW;
        out.height = newH;
        const ctx = out.getContext('2d');
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, newW, newH);
        ctx.translate(newW / 2, newH / 2);
        ctx.rotate(rad);
        ctx.drawImage(srcCanvas, -w / 2, -h / 2);
        return out;
    }

    function horizontalProjectionVariance(canvas) {
        const ctx = canvas.getContext('2d');
        const w = canvas.width, h = canvas.height;
        const data = ctx.getImageData(0, 0, w, h).data;
        const rowSums = new Float64Array(h);
        for (let y = 0; y < h; y++) {
            let sum = 0;
            const rowStart = y * w * 4;
            for (let x = 0; x < w; x++) {
                const i = rowStart + x * 4;
                const lum = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
                sum += 255 - lum;
            }
            rowSums[y] = sum;
        }
        let mean = 0;
        for (let y = 0; y < h; y++) mean += rowSums[y];
        mean /= h;
        let variance = 0;
        for (let y = 0; y < h; y++) variance += (rowSums[y] - mean) * (rowSums[y] - mean);
        return variance / h;
    }

    function estimateSkewAngle(fullResCanvas) {
        const targetW = 300;
        const scale = Math.min(1, targetW / fullResCanvas.width);
        const w = Math.max(1, Math.round(fullResCanvas.width * scale));
        const h = Math.max(1, Math.round(fullResCanvas.height * scale));
        const small = document.createElement('canvas');
        small.width = w;
        small.height = h;
        small.getContext('2d').drawImage(fullResCanvas, 0, 0, w, h);

        let bestAngle = 0;
        let bestScore = -Infinity;
        for (let angle = -7; angle <= 7; angle += 0.5) {
            const rotated = rotateCanvasSameSize(small, angle);
            const score = horizontalProjectionVariance(rotated);
            if (score > bestScore) {
                bestScore = score;
                bestAngle = angle;
            }
        }
        return bestAngle;
    }

    // ---------- Auto-crop (content bounding box) ----------

    function detectContentBounds(canvas) {
        const targetW = 400;
        const scale = Math.min(1, targetW / canvas.width);
        const w = Math.max(1, Math.round(canvas.width * scale));
        const h = Math.max(1, Math.round(canvas.height * scale));
        const small = document.createElement('canvas');
        small.width = w;
        small.height = h;
        small.getContext('2d').drawImage(canvas, 0, 0, w, h);
        const data = small.getContext('2d').getImageData(0, 0, w, h).data;

        const lum = new Float32Array(w * h);
        let minLum = 255, maxLum = 0;
        for (let p = 0; p < w * h; p++) {
            const i = p * 4;
            const l = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
            lum[p] = l;
            if (l < minLum) minLum = l;
            if (l > maxLum) maxLum = l;
        }

        // Fallback: flat/blank image, can't segment -> use whole frame
        if (maxLum - minLum < 10) {
            return { x: 0, y: 0, w: canvas.width, h: canvas.height };
        }

        const threshold = minLum + (maxLum - minLum) * 0.55;
        const rowDark = new Float32Array(h);
        const colDark = new Float32Array(w);
        for (let y = 0; y < h; y++) {
            let c = 0;
            for (let x = 0; x < w; x++) {
                if (lum[y * w + x] < threshold) c++;
            }
            rowDark[y] = c / w;
        }
        for (let x = 0; x < w; x++) {
            let c = 0;
            for (let y = 0; y < h; y++) {
                if (lum[y * w + x] < threshold) c++;
            }
            colDark[x] = c / h;
        }

        const rowThresh = 0.015, colThresh = 0.015;
        let top = 0, bottom = h - 1, left = 0, right = w - 1;
        while (top < bottom && rowDark[top] < rowThresh) top++;
        while (bottom > top && rowDark[bottom] < rowThresh) bottom--;
        while (left < right && colDark[left] < colThresh) left++;
        while (right > left && colDark[right] < colThresh) right--;

        if (bottom - top < h * 0.1 || right - left < w * 0.1) {
            return { x: 0, y: 0, w: canvas.width, h: canvas.height };
        }

        const padX = (right - left) * 0.03;
        const padY = (bottom - top) * 0.03;
        left = Math.max(0, left - padX);
        right = Math.min(w - 1, right + padX);
        top = Math.max(0, top - padY);
        bottom = Math.min(h - 1, bottom + padY);

        const scaleBack = canvas.width / w;
        return {
            x: Math.round(left * scaleBack),
            y: Math.round(top * scaleBack),
            w: Math.round((right - left) * scaleBack),
            h: Math.round((bottom - top) * scaleBack)
        };
    }

    // ---------- Crop stage UI (draggable corners) ----------

    function showScreen(name) {
        screenCapture.classList.toggle('hidden', name !== 'capture');
        screenCrop.classList.toggle('hidden', name !== 'crop');
    }

    function positionHandlesFromRect() {
        const { x, y, w, h } = cropRect;
        cropRectBox.style.left = `${x}px`;
        cropRectBox.style.top = `${y}px`;
        cropRectBox.style.width = `${w}px`;
        cropRectBox.style.height = `${h}px`;

        handles.tl.style.left = `${x}px`; handles.tl.style.top = `${y}px`;
        handles.tr.style.left = `${x + w}px`; handles.tr.style.top = `${y}px`;
        handles.bl.style.left = `${x}px`; handles.bl.style.top = `${y + h}px`;
        handles.br.style.left = `${x + w}px`; handles.br.style.top = `${y + h}px`;
    }

    function clampRect() {
        const stageW = cropStage.clientWidth;
        const stageH = cropStage.clientHeight;
        cropRect.x = Math.max(0, Math.min(cropRect.x, stageW - 20));
        cropRect.y = Math.max(0, Math.min(cropRect.y, stageH - 20));
        cropRect.w = Math.max(20, Math.min(cropRect.w, stageW - cropRect.x));
        cropRect.h = Math.max(20, Math.min(cropRect.h, stageH - cropRect.y));
    }

    function setupCropHandleDragging() {
        Object.entries(handles).forEach(([corner, handle]) => {
            let dragging = false;

            const onMove = (clientX, clientY) => {
                const stageRect = cropStage.getBoundingClientRect();
                const px = clientX - stageRect.left;
                const py = clientY - stageRect.top;

                if (corner === 'tl') {
                    const right = cropRect.x + cropRect.w;
                    const bottom = cropRect.y + cropRect.h;
                    cropRect.x = Math.min(px, right - 20);
                    cropRect.y = Math.min(py, bottom - 20);
                    cropRect.w = right - cropRect.x;
                    cropRect.h = bottom - cropRect.y;
                } else if (corner === 'tr') {
                    const bottom = cropRect.y + cropRect.h;
                    cropRect.y = Math.min(py, bottom - 20);
                    cropRect.w = Math.max(20, px - cropRect.x);
                    cropRect.h = bottom - cropRect.y;
                } else if (corner === 'bl') {
                    const right = cropRect.x + cropRect.w;
                    cropRect.x = Math.min(px, right - 20);
                    cropRect.w = right - cropRect.x;
                    cropRect.h = Math.max(20, py - cropRect.y);
                } else if (corner === 'br') {
                    cropRect.w = Math.max(20, px - cropRect.x);
                    cropRect.h = Math.max(20, py - cropRect.y);
                }
                clampRect();
                positionHandlesFromRect();
            };

            handle.addEventListener('pointerdown', (e) => {
                dragging = true;
                handle.setPointerCapture(e.pointerId);
                e.preventDefault();
            });
            handle.addEventListener('pointermove', (e) => {
                if (!dragging) return;
                onMove(e.clientX, e.clientY);
            });
            handle.addEventListener('pointerup', (e) => {
                dragging = false;
                try { handle.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
            });
            handle.addEventListener('pointercancel', () => { dragging = false; });
        });
    }

    setupCropHandleDragging();

    // ---------- Capture -> process pipeline ----------

    async function processCapturedFile(file) {
        showScreen('crop');
        cropProcessingText.classList.remove('hidden');
        cropRectBox.classList.add('hidden');
        Object.values(handles).forEach(h => h.classList.add('hidden'));

        const img = await loadImageFromFile(file);
        const fullCanvas = imageToCanvas(img);

        // Let the "processing" message paint before the (synchronous, can be
        // a few hundred ms on a big photo) deskew/crop analysis runs.
        await new Promise(r => setTimeout(r, 30));

        const angle = estimateSkewAngle(fullCanvas);
        const deskewed = rotateCanvasExpand(fullCanvas, -angle);
        const bounds = detectContentBounds(deskewed);

        pendingDeskewedCanvas = deskewed;

        cropImage.src = deskewed.toDataURL('image/jpeg', 0.9);
        await new Promise(resolve => {
            if (cropImage.complete) resolve();
            else cropImage.onload = resolve;
        });

        displayScale = deskewed.width / cropImage.clientWidth;
        cropRect = {
            x: bounds.x / displayScale,
            y: bounds.y / displayScale,
            w: bounds.w / displayScale,
            h: bounds.h / displayScale
        };
        clampRect();
        positionHandlesFromRect();

        cropProcessingText.classList.add('hidden');
        cropRectBox.classList.remove('hidden');
        Object.values(handles).forEach(h => h.classList.remove('hidden'));
    }

    function confirmCrop() {
        if (!pendingDeskewedCanvas) return;
        const sx = Math.round(cropRect.x * displayScale);
        const sy = Math.round(cropRect.y * displayScale);
        const sw = Math.round(cropRect.w * displayScale);
        const sh = Math.round(cropRect.h * displayScale);

        const outCanvas = document.createElement('canvas');
        outCanvas.width = sw;
        outCanvas.height = sh;
        outCanvas.getContext('2d').drawImage(pendingDeskewedCanvas, sx, sy, sw, sh, 0, 0, sw, sh);

        outCanvas.toBlob((blob) => {
            if (!blob) return;
            addPageToQueue(blob, outCanvas.toDataURL('image/jpeg', 0.6));
            pendingDeskewedCanvas = null;
            showScreen('capture');
        }, 'image/jpeg', 0.92);
    }

    function addPageToQueue(blob, thumbUrl) {
        queue.push({ id: nextId++, blob, thumbUrl });
        renderQueue();
    }

    function removeFromQueue(id) {
        queue = queue.filter(p => p.id !== id);
        renderQueue();
    }

    function renderQueue() {
        queueCountBadge.textContent = `${queue.length} page${queue.length === 1 ? '' : 's'}`;
        queueStripWrap.classList.toggle('hidden', queue.length === 0);
        compilePanel.classList.toggle('hidden', queue.length === 0);

        queueStrip.innerHTML = queue.map((p, idx) => `
            <div class="relative flex-shrink-0 w-16">
                <img src="${p.thumbUrl}" class="w-16 h-20 object-cover rounded-lg border border-[#d6cbba] shadow-sm">
                <span class="absolute -top-1 -left-1 bg-[#0f4c81] text-white text-[10px] font-bold w-4 h-4 rounded-full flex items-center justify-center">${idx + 1}</span>
                <button data-remove-id="${p.id}" class="absolute -top-1 -right-1 bg-rose-600 text-white text-[10px] w-4 h-4 rounded-full flex items-center justify-center shadow">
                    <i class="fa-solid fa-xmark"></i>
                </button>
            </div>
        `).join('');

        queueStrip.querySelectorAll('[data-remove-id]').forEach(btn => {
            btn.addEventListener('click', () => {
                removeFromQueue(parseInt(btn.getAttribute('data-remove-id'), 10));
            });
        });
    }

    // ---------- Compile queue into one document ----------

    async function compileQueue() {
        if (queue.length === 0) return;
        const format = document.querySelector('input[name="compile-format"]:checked').value;
        const title = compileTitle.value || 'Lisan al-Dawat Captured Document';
        const preset = compilePreset.value;

        btnCompile.disabled = true;
        btnCompile.classList.add('opacity-50');
        compileStatus.textContent = `Uploading & OCR-ing ${queue.length} page(s)...`;

        try {
            const formData = new FormData();
            queue.forEach((p, idx) => {
                formData.append('files', p.blob, `page_${idx + 1}.jpg`);
            });
            formData.append('preset', preset);
            formData.append('export_format', format);
            formData.append('title', title);

            const response = await fetch('/api/compile-captured-pages', {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                let detail = 'Failed to compile document';
                try {
                    const errData = await response.json();
                    detail = errData.detail || detail;
                } catch (e) { /* ignore */ }
                throw new Error(detail);
            }

            const blob = await response.blob();
            const ext = format === 'searchable_pdf' ? 'pdf' : 'docx';
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `${title.replace(/[^\w\- ]/g, '') || 'LSD_Captured_Document'}.${ext}`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);

            compileStatus.textContent = `Done! Document with ${queue.length} page(s) downloaded.`;
        } catch (err) {
            console.error('Compile error:', err);
            compileStatus.textContent = '';
            alert('Error compiling document: ' + err.message);
        } finally {
            btnCompile.disabled = false;
            btnCompile.classList.remove('opacity-50');
        }
    }

    // ---------- Wiring ----------

    btnCapture.addEventListener('click', () => cameraInput.click());
    cameraInput.addEventListener('change', (e) => {
        if (e.target.files && e.target.files.length > 0) {
            processCapturedFile(e.target.files[0]);
        }
        e.target.value = '';
    });

    btnRetake.addEventListener('click', () => {
        pendingDeskewedCanvas = null;
        showScreen('capture');
    });
    btnConfirmCrop.addEventListener('click', confirmCrop);
    btnCompile.addEventListener('click', compileQueue);

    async function loadPresets() {
        try {
            const res = await fetch('/api/presets');
            const data = await res.json();
            if (data.success && data.presets) {
                const existing = new Set(Array.from(compilePreset.options).map(o => o.value));
                Object.entries(data.presets).forEach(([key, val]) => {
                    if (!existing.has(key)) {
                        const opt = document.createElement('option');
                        opt.value = key;
                        opt.textContent = val.name || key;
                        compilePreset.appendChild(opt);
                    }
                });
            }
        } catch (e) {
            console.error('Preset load error:', e);
        }
    }

    loadPresets();
    renderQueue();
});
