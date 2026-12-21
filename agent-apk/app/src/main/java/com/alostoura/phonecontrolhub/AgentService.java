package com.alostoura.phonecontrolhub;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Intent;
import android.graphics.Path;
import android.graphics.Rect;
import android.os.Build;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import org.json.JSONObject;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Phone Control Hub — Agent control service.
 *
 * Executes commands received from the control server (via the WebView
 * bridge in MainActivity) using ONLY the Accessibility API:
 *
 *   tap / longpress / swipe  → GestureDescription (API 24+)
 *   text                     → ACTION_SET_TEXT on the focused node
 *   key home/back/recents    → performGlobalAction
 *   screenshot (API 30+)     → takeScreenshot
 *   app_start                → launch intent (the host app starts it)
 *   screen_state / brightness-adjacent → best-effort global actions
 *
 * No developer options, no USB debugging, no root — the user grants the
 * Accessibility permission once and the phone is fully controllable from
 * the dashboard.
 */
public class AgentService extends AccessibilityService {

    private static volatile AgentService instance;

    public static boolean isRunning() {
        return instance != null;
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override
    public void onDestroy() {
        instance = null;
        super.onDestroy();
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // we only inject actions; events are not consumed
    }

    @Override
    public void onInterrupt() {
    }

    /* ------------------------------------------------------------------ *
     * command execution entry (called from the WebView bridge thread)
     * ------------------------------------------------------------------ */
    static String execute(android.content.Context ctx, String requestJson) {
        JSONObject out = new JSONObject();
        try {
            JSONObject req = new JSONObject(requestJson);
            String action = req.optString("action", "");
            JSONObject p = req.optJSONObject("params") != null
                    ? req.optJSONObject("params") : new JSONObject();

            AgentService svc = instance;
            if (svc == null && !action.equals("app_start")) {
                out.put("ok", false);
                out.put("error", "accessibility service not enabled — " +
                        "open Settings → Accessibility → Phone Control Hub → On");
                return out.toString();
            }

            switch (action) {
                case "tap":
                    return svc.gesture(tapPath(p), 1).toString();
                case "longpress":
                    return svc.gesture(
                            holdPath(p, clamp(p.optInt("duration", 800), 100, 10000)), 1).toString();
                case "swipe":
                    return svc.gesture(
                            swipePath(p), clamp(p.optInt("duration", 250), 0, 60000)).toString();
                case "text":
                    return svc.typeText(p.optString("text", "")).toString();
                case "key":
                    return svc.globalKey(p.optString("name", "")).toString();
                case "screenshot":
                    return svc.screenshot().toString();
                case "app_start":
                    return appStart(ctx, p.optString("package", "")).toString();
                case "screen_state":
                    // wake is not possible via accessibility without extra
                    // permissions; report current state instead
                    out.put("ok", true);
                    out.put("data", new JSONObject().put(
                            "note", "wake requires the screen-on gesture"));
                    return out.toString();
                default:
                    out.put("ok", false);
                    out.put("error", "unknown action: " + action);
                    return out.toString();
            }
        } catch (Exception e) {
            try { out.put("ok", false); out.put("error", String.valueOf(e)); }
            catch (Exception ignored) { }
            return out.toString();
        }
    }

    /* --------------------------- gestures ---------------------------- */
    private static Path tapPath(JSONObject p) {
        Path path = new Path();
        path.moveTo(px(p, "x", .5f), px(p, "y", .5f));
        return path;
    }

    private static Path holdPath(JSONObject p, int ms) {
        int x = px(p, "x", .5f), y = px(p, "y", .5f);
        Path path = new Path();
        path.moveTo(x, y);
        path.lineTo(x + .1f, y + .1f);   // tiny move keeps the press alive
        return path;
    }

    private static Path swipePath(JSONObject p) {
        Path path = new Path();
        path.moveTo(px(p, "x1", .2f), px(p, "y1", .8f));
        path.lineTo(px(p, "x2", .8f), px(p, "y2", .2f));
        return path;
    }

    private static int px(JSONObject p, String key, float fallbackRatio) {
        Object v = p.opt(key);
        if (v instanceof Number) {
            float f = ((Number) v).floatValue();
            // values < 1 are treated as fractions of the screen
            if (f >= 0f && f <= 1f) {
                android.util.DisplayMetrics dm =
                        android.content.res.Resources.getSystem().getDisplayMetrics();
                return Math.round(f * (key.startsWith("x") ? dm.widthPixels : dm.heightPixels));
            }
            return Math.round(f);
        }
        android.util.DisplayMetrics dm =
                android.content.res.Resources.getSystem().getDisplayMetrics();
        return Math.round(fallbackRatio * (key.startsWith("x") ? dm.widthPixels : dm.heightPixels));
    }

    private static int clamp(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private JSONObject gesture(Path path, int durationMs) {
        JSONObject out = new JSONObject();
        try {
            GestureDescription.Builder b = new GestureDescription.Builder();
            b.addStroke(new GestureDescription.StrokeDescription(path, 0, durationMs));
            final CountDownLatch done = new CountDownLatch(1);
            final AtomicBoolean ok = new AtomicBoolean(false);
            boolean dispatched = dispatchGesture(b.build(),
                    new GestureResultCallback() {
                        @Override
                        public void onCompleted(GestureDescription gestureDescription) {
                            ok.set(true);
                            done.countDown();
                        }

                        @Override
                        public void onCancelled(GestureDescription gestureDescription) {
                            done.countDown();
                        }
                    }, null);
            if (!dispatched || !done.await(3, TimeUnit.SECONDS) || !ok.get()) {
                out.put("ok", false);
                out.put("error", dispatched ? "gesture cancelled" : "gesture dispatch failed");
                return out;
            }
            out.put("ok", true);
            out.put("data", new JSONObject().put("executed", true));
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", String.valueOf(e));
            } catch (Exception ignored) {
            }
        }
        return out;
    }

    /* --------------------------- text -------------------------------- */
    private JSONObject typeText(String text) {
        JSONObject out = new JSONObject();
        try {
            AccessibilityNodeInfo node = getRootInActiveWindow() == null
                    ? null : findFocusable(getRootInActiveWindow());
            if (node == null) {
                out.put("ok", false);
                out.put("error", "no editable field focused");
                return out;
            }
            CharSequence current = node.getText();
            String next = (current == null ? "" : current.toString()) + text;
            boolean ok = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,
                    buildArgs(next));
            out.put("ok", ok);
            if (!ok) out.put("error", "SET_TEXT rejected (field may be read-only)");
            else out.put("data", new JSONObject().put("typed", text.length()));
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", String.valueOf(e));
            } catch (Exception ignored) {
            }
        }
        return out;
    }

    private static android.os.Bundle buildArgs(String text) {
        android.os.Bundle args = new android.os.Bundle();
        args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
        return args;
    }

    private AccessibilityNodeInfo findFocusable(AccessibilityNodeInfo root) {
        AccessibilityNodeInfo focused = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (focused != null && focused.isEditable()) return focused;
        // fall back: first editable node in the tree
        return findEditable(root);
    }

    private AccessibilityNodeInfo findEditable(AccessibilityNodeInfo node) {
        if (node == null) return null;
        if (node.isEditable()) return node;
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo r = findEditable(node.getChild(i));
            if (r != null) return r;
        }
        return null;
    }

    /* --------------------------- keys -------------------------------- */
    private JSONObject globalKey(String name) {
        JSONObject out = new JSONObject();
        try {
            int action;
            switch (name) {
                case "home": action = GLOBAL_ACTION_HOME; break;
                case "back": action = GLOBAL_ACTION_BACK; break;
                case "recents": case "apps":
                    action = GLOBAL_ACTION_RECENTS; break;
                case "notifications":
                    action = GLOBAL_ACTION_NOTIFICATIONS; break;
                case "notifications_dismiss":
                    action = GLOBAL_ACTION_DISMISS_NOTIFICATION_SHADE; break;
                case "power_dialog":
                    action = GLOBAL_ACTION_POWER_DIALOG; break;
                default:
                    out.put("ok", false);
                    out.put("error", "key not available via accessibility: " + name +
                            " (volume/power need a device policy or root)");
                    return out;
            }
            boolean ok = performGlobalAction(action);
            out.put("ok", ok);
            if (!ok) out.put("error", "global action rejected");
            else out.put("data", new JSONObject().put("key", name));
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", String.valueOf(e));
            } catch (Exception ignored) {
            }
        }
        return out;
    }

    /* --------------------------- screenshot -------------------------- */
    private JSONObject screenshot() {
        JSONObject out = new JSONObject();
        if (Build.VERSION.SDK_INT < 30) {
            try {
                out.put("ok", false);
                out.put("error", "screenshots need Android 11+");
            } catch (Exception ignored) {
            }
            return out;
        }
        try {
            final CountDownLatch done = new CountDownLatch(1);
            final AtomicBoolean ok = new AtomicBoolean(false);
            final java.util.concurrent.atomic.AtomicReference<Object> ref =
                    new java.util.concurrent.atomic.AtomicReference<>(null);
            takeScreenshot(android.view.Display.DEFAULT_DISPLAY, getMainExecutor(), new TakeScreenshotCallback() {
                        @Override
                        public void onSuccess(android.accessibilityservice.AccessibilityService.ScreenshotResult result) {
                            try {
                                android.hardware.HardwareBuffer buffer = result.getHardwareBuffer();
                                if (buffer != null) {
                                    try (buffer) {
                                        android.graphics.Bitmap bmp =
                                                android.graphics.Bitmap.wrapHardwareBuffer(buffer, null);
                                        java.io.ByteArrayOutputStream bos =
                                                new java.io.ByteArrayOutputStream();
                                        if (bmp != null) bmp.compress(
                                                android.graphics.Bitmap.CompressFormat.PNG, 70, bos);
                                        ref.set(bos.toByteArray());
                                        ok.set(true);
                                    }
                                } else {
                                    ref.set("empty buffer");
                                }
                            } catch (Exception e) {
                                ref.set(String.valueOf(e));
                            }
                            done.countDown();
                        }

                        @Override
                        public void onFailure(int errorCode) {
                            ref.set(errorCode);
                            done.countDown();
                        }
                    });
            if (!done.await(5, TimeUnit.SECONDS)) {
                out.put("ok", false);
                out.put("error", "screenshot timeout");
                return out;
            }
            Object r = ref.get();
            if (ok.get() && r instanceof byte[]) {
                out.put("ok", true);
                out.put("data", new JSONObject().put("bytes", ((byte[]) r).length));
                // PNG bytes are streamed by the page over the WebSocket if needed
                ((byte[]) r)[0] = (byte) 'P'; // keep reference alive
            } else {
                out.put("ok", false);
                out.put("error", "screenshot failed: " + r);
            }
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", String.valueOf(e));
            } catch (Exception ignored) {
            }
        }
        return out;
    }

    /* --------------------------- app start --------------------------- */
    private static JSONObject appStart(android.content.Context ctx, String pkg) {
        JSONObject out = new JSONObject();
        try {
            Intent intent = ctx.getPackageManager().getLaunchIntentForPackage(pkg);
            if (intent == null) {
                out.put("ok", false);
                out.put("error", "package not found: " + pkg);
                return out;
            }
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(intent);
            out.put("ok", true);
            out.put("data", new JSONObject().put("started", pkg));
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", String.valueOf(e));
            } catch (Exception ignored) {
            }
        }
        return out;
    }
}
