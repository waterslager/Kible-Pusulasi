package com.kible.pusulasi;

import android.app.Activity;
import android.content.Context;
import android.media.AudioAttributes;
import android.hardware.GeomagneticField;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Build;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.os.VibratorManager;
import android.view.View;
import android.view.Window;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Kıble Pusulası yerel eklentisi.
 *  - vibrate({duration})                : "alarm" kullanımlı titreşim (sessiz/DND ayarlarından etkilenmez)
 *  - declination({lat, lon, alt})       : manyetik sapma (derece, doğu +) — GeomagneticField / WMM
 *  - startAccuracy() / stopAccuracy()   : manyetik sensör kalibrasyon doğruluğu → "accuracy" olayı {level 0-3}
 *  - setupWindow(Activity)  [static]    : durum/gezinme çubuğu rengi, açık ikonlar, ekranı açık tut
 */
@CapacitorPlugin(name = "KibleNative")
public class KibleNativePlugin extends Plugin {

    private static final int APP_BG = 0xFF101C18;   // index.html ile aynı gövde rengi

    // Sensör doğruluğu: 0 güvenilmez, 1 düşük, 2 orta, 3 yüksek (SensorManager.SENSOR_STATUS_*)
    private SensorManager sensorManager;
    private SensorEventListener accuracyListener;
    private boolean accuracyWanted = false;
    private int lastAccuracy = -1;

    @SuppressWarnings("deprecation")
    @PluginMethod
    public void vibrate(PluginCall call) {
        Integer d = call.getInt("duration", 300);
        int duration = (d == null) ? 300 : d;

        Vibrator v;
        if (Build.VERSION.SDK_INT >= 31) {
            VibratorManager vm = (VibratorManager) getContext().getSystemService(Context.VIBRATOR_MANAGER_SERVICE);
            v = (vm == null) ? null : vm.getDefaultVibrator();
        } else {
            v = (Vibrator) getContext().getSystemService(Context.VIBRATOR_SERVICE);
        }
        if (v == null || !v.hasVibrator()) {
            call.reject("Bu cihazda titresim motoru yok");
            return;
        }

        try {
            if (Build.VERSION.SDK_INT >= 26) {
                AudioAttributes attrs = new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build();
                v.vibrate(VibrationEffect.createOneShot(duration, VibrationEffect.DEFAULT_AMPLITUDE), attrs);
            } else {
                v.vibrate(duration);
            }
            call.resolve();
        } catch (Exception e) {
            call.reject("Titresim hatasi: " + e.getMessage());
        }
    }

    @PluginMethod
    public void declination(PluginCall call) {
        Double lat = call.getDouble("lat");
        Double lon = call.getDouble("lon");
        Double alt = call.getDouble("alt", 0.0);
        if (lat == null || lon == null) {
            call.reject("Konum bilgisi eksik");
            return;
        }
        try {
            GeomagneticField f = new GeomagneticField(
                lat.floatValue(), lon.floatValue(),
                (alt == null) ? 0f : alt.floatValue(),
                System.currentTimeMillis());
            JSObject ret = new JSObject();
            ret.put("declination", (double) f.getDeclination());
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("Sapma hesaplanamadi: " + e.getMessage());
        }
    }

    @PluginMethod
    public void startAccuracy(PluginCall call) {
        accuracyWanted = true;
        if (!registerAccuracy()) {
            call.reject("Manyetik sensor bulunamadi");
            return;
        }
        call.resolve();
    }

    @PluginMethod
    public void stopAccuracy(PluginCall call) {
        accuracyWanted = false;
        unregisterAccuracy();
        call.resolve();
    }

    private boolean registerAccuracy() {
        if (accuracyListener != null) return true;
        sensorManager = (SensorManager) getContext().getSystemService(Context.SENSOR_SERVICE);
        Sensor mag = (sensorManager == null) ? null : sensorManager.getDefaultSensor(Sensor.TYPE_MAGNETIC_FIELD);
        if (mag == null) return false;
        lastAccuracy = -1;
        accuracyListener = new SensorEventListener() {
            @Override public void onSensorChanged(SensorEvent event) { reportAccuracy(event.accuracy); }
            @Override public void onAccuracyChanged(Sensor sensor, int accuracy) { reportAccuracy(accuracy); }
        };
        return sensorManager.registerListener(accuracyListener, mag, SensorManager.SENSOR_DELAY_NORMAL);
    }

    private void unregisterAccuracy() {
        if (sensorManager != null && accuracyListener != null) {
            sensorManager.unregisterListener(accuracyListener);
        }
        accuracyListener = null;
    }

    private void reportAccuracy(int level) {
        if (level == lastAccuracy) return;
        lastAccuracy = level;
        JSObject o = new JSObject();
        o.put("level", level);
        notifyListeners("accuracy", o);
    }

    @Override
    protected void handleOnPause() {
        unregisterAccuracy();               // arka planda pil harcama
        super.handleOnPause();
    }

    @Override
    protected void handleOnResume() {
        super.handleOnResume();
        if (accuracyWanted) registerAccuracy();
    }

    @Override
    protected void handleOnDestroy() {
        unregisterAccuracy();
        super.handleOnDestroy();
    }

    @SuppressWarnings("deprecation")
    static void setupWindow(Activity a) {
        Window w = a.getWindow();
        w.getDecorView().setBackgroundColor(APP_BG);               // çubukların altında kalan alan
        w.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); // pusula açıkken ekran sönmesin
        w.setStatusBarColor(APP_BG);                                // Android 14 ve altı; yenisinde alttaki renk görünür
        w.setNavigationBarColor(APP_BG);

        // Koyu zeminde açık renkli (beyaz) saat/pil/gezinme ikonları
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = w.getInsetsController();
            if (c != null) {
                c.setSystemBarsAppearance(0,
                    WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                        | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);
            }
        } else {
            View dv = w.getDecorView();
            dv.setSystemUiVisibility(dv.getSystemUiVisibility() & ~(0x00002000 | 0x00000010));
        }
    }
}
