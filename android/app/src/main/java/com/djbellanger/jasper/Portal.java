package com.djbellanger.jasper;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.SweepGradient;
import android.os.Build;
import android.view.RoundedCorner;
import android.view.View;
import android.view.WindowInsets;
import android.view.animation.LinearInterpolator;

/** The portal border: a glowing ring around the whole screen while the panel is open, so it's obvious JASPER is
 *  on. Cyan with an amber streak that spins. Listening: brighter as you talk. Thinking: faster. Speaking: slow
 *  with a pulse. Spec: docs/DESIGN.md, "Assistant panel layout". */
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
        // Follow the screen's own rounded corners where Android tells us them
        if (Build.VERSION.SDK_INT >= 31) {
            RoundedCorner rc = in.getRoundedCorner(RoundedCorner.POSITION_TOP_LEFT);
            if (rc != null && rc.getRadius() > 0) corner = rc.getRadius();
        }
        return in;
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
    }
}
