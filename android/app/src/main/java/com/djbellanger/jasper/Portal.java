package com.djbellanger.jasper;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Path;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.SweepGradient;
import android.os.Build;
import android.view.DisplayCutout;
import android.view.RoundedCorner;
import android.view.View;
import android.view.WindowInsets;
import android.view.animation.LinearInterpolator;

import java.util.ArrayList;
import java.util.List;

/** The portal border: a glowing ring around the whole screen while the panel is open, so it's obvious JASPER is
 *  on. Cyan with an amber streak that spins. Listening: brighter as you talk. Thinking: faster. Speaking: slow
 *  with a pulse. A small ring also circles the front camera cutout, spinning the other way. Spec: docs/DESIGN.md, "Assistant panel layout". */
final class Portal extends View {
    static final int OFF = 0, LISTENING = 1, THINKING = 2, SPEAKING = 3;

    private static final int LAYERS = 6;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Matrix spin = new Matrix();
    private final RectF box = new RectF();
    private final float base;
    private SweepGradient shader;
    private ValueAnimator ticker;
    private long last;
    private int state = OFF;
    private float angle, level = 0.35f, target = 0.35f, shown;   // shown: 0 hidden .. 1 full, eased
    private float corner;
    private final List<RectF> holes = new ArrayList<>();          // camera cutouts, in screen pixels
    private final List<SweepGradient> holeShaders = new ArrayList<>();

    Portal(Context c) {
        super(c);
        base = c.getResources().getDisplayMetrics().density * 2f;
        corner = base * 14;
        paint.setStyle(Paint.Style.STROKE);
        setWillNotDraw(false);
        setClickable(false);
    }

    @Override
    public WindowInsets onApplyWindowInsets(WindowInsets in) {
        readInsets(in);
        return in;
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        readInsets(getRootWindowInsets());
    }

    /** The screen's rounded corners and camera cutouts, where Android tells us them. */
    private void readInsets(WindowInsets in) {
        if (in == null) return;
        if (Build.VERSION.SDK_INT >= 31) {
            RoundedCorner rc = in.getRoundedCorner(RoundedCorner.POSITION_TOP_LEFT);
            if (rc != null && rc.getRadius() > 0) corner = rc.getRadius();
        }
        if (Build.VERSION.SDK_INT >= 28) {
            holes.clear();
            holeShaders.clear();
            DisplayCutout dc = in.getDisplayCutout();
            if (dc == null) return;
            // The bounding rects are often a whole strip down to the bottom of the status bar, not the camera.
            // Android 12+ also gives the cutout's real shape: use that when there is one.
            List<RectF> found = new ArrayList<>();
            if (Build.VERSION.SDK_INT >= 31) {
                Path shape = dc.getCutoutPath();
                if (shape != null && !shape.isEmpty()) {
                    RectF b = new RectF();
                    shape.computeBounds(b, true);
                    if (!b.isEmpty()) found.add(b);
                }
            }
            if (found.isEmpty()) {
                for (Rect r : dc.getBoundingRects()) {
                    if (r.isEmpty()) continue;
                    RectF b = new RectF(r);
                    // A tall strip with a punch-hole camera in it: guess a circle as wide as the strip, centered
                    if (b.height() > b.width() * 1.3f) {
                        float cy = b.centerY(), half = b.width() / 2f;
                        b.set(b.left, cy - half, b.right, cy + half);
                    }
                    found.add(b);
                }
            }
            for (RectF b : found) {
                holes.add(b);
                holeShaders.add(new SweepGradient(b.centerX(), b.centerY(),
                        new int[]{Look.ACCENT, Look.WARN, Look.ACCENT, Look.ACCENT & 0x00FFFFFF | 0x55000000, Look.ACCENT},
                        new float[]{0f, 0.25f, 0.5f, 0.75f, 1f}));
            }
        }
    }

    void set(int s) {
        state = s;
        if (s == LISTENING) target = 0.35f;
        if (s != OFF) start();
    }

    /** The mic level from the recognizer, roughly -2 (quiet) to 10 (loud). */
    void level(float rmsDb) {
        if (state == LISTENING) target = Math.max(0.35f, Math.min(1f, (rmsDb + 2f) / 10f));
    }

    private void start() {
        if (ticker != null) return;
        last = System.nanoTime();
        ticker = ValueAnimator.ofFloat(0f, 1f);
        ticker.setDuration(1000);
        ticker.setRepeatCount(ValueAnimator.INFINITE);
        ticker.setInterpolator(new LinearInterpolator());
        ticker.addUpdateListener(a -> step());
        ticker.start();
    }

    void stop() {
        state = OFF;
        shown = 0;
        if (ticker != null) ticker.cancel();
        ticker = null;
        invalidate();
    }

    private void step() {
        long now = System.nanoTime();
        float dt = Math.min(0.05f, (now - last) / 1e9f);
        last = now;
        float turnsPerSec = state == THINKING ? 1.1f : state == SPEAKING ? 0.25f : 0.45f;
        angle = (angle + 360f * turnsPerSec * dt) % 360f;
        if (state == SPEAKING) target = 0.55f + 0.25f * (float) Math.sin(now / 1e9 * 4.0);
        if (state == THINKING) target = 0.7f;
        level += (target - level) * Math.min(1f, dt * 10f);
        float want = state == OFF ? 0f : 1f;
        shown += (want - shown) * Math.min(1f, dt * 6f);
        if (state == OFF && shown < 0.01f) {
            stop();
            return;
        }
        invalidate();
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        int a = Look.ACCENT, w2 = Look.WARN, clear = Look.ACCENT & 0x00FFFFFF | 0x55000000;
        shader = new SweepGradient(w / 2f, h / 2f,
                new int[]{a, clear, a, w2, w2, a, clear, a},
                new float[]{0f, 0.18f, 0.33f, 0.44f, 0.56f, 0.67f, 0.82f, 1f});
        paint.setShader(shader);
    }

    @Override
    protected void onDraw(Canvas c) {
        if (shader == null || shown <= 0.01f) return;
        spin.setRotate(angle, getWidth() / 2f, getHeight() / 2f);
        shader.setLocalMatrix(spin);
        // Wide faint strokes underneath, a thin bright one on top: a glow without a costly blur
        for (int i = LAYERS - 1; i >= 0; i--) {
            float w = base * (1f + i * 1.1f) * (0.7f + 0.5f * level);
            float alpha = (i == 0 ? 1f : 0.3f / i) * level * shown;
            paint.setStrokeWidth(w);
            paint.setAlpha((int) (255 * Math.min(1f, alpha)));
            float inset = base * 0.5f;
            box.set(inset, inset, getWidth() - inset, getHeight() - inset);
            c.drawRoundRect(box, corner, corner, paint);
        }
        drawHoles(c);
        paint.setShader(shader);
    }

    /** A ribbon round each camera cutout: a circle for a punch-hole camera, a pill for a notch. */
    private void drawHoles(Canvas c) {
        for (int h = 0; h < holes.size(); h++) {
            RectF r = holes.get(h);
            SweepGradient s = holeShaders.get(h);
            spin.setRotate(-angle * 1.5f, r.centerX(), r.centerY());
            s.setLocalMatrix(spin);
            paint.setShader(s);
            float gap = base * 1.5f;
            boolean round = Math.abs(r.width() - r.height()) < Math.max(r.width(), r.height()) * 0.25f;
            for (int i = LAYERS - 2; i >= 0; i--) {
                float w = base * 0.8f * (1f + i * 0.9f) * (0.7f + 0.5f * level);
                float alpha = (i == 0 ? 1f : 0.3f / i) * level * shown;
                paint.setStrokeWidth(w);
                paint.setAlpha((int) (255 * Math.min(1f, alpha)));
                if (round) {
                    c.drawCircle(r.centerX(), r.centerY(), Math.max(r.width(), r.height()) / 2f + gap, paint);
                } else {
                    box.set(r.left - gap, r.top - gap, r.right + gap, r.bottom + gap);
                    float rad = box.height() / 2f;
                    c.drawRoundRect(box, rad, rad, paint);
                }
            }
        }
    }
}
