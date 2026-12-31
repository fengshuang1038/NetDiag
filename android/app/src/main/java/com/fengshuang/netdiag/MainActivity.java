package com.fengshuang.netdiag;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** WebView 容器：复用桌面版 UI，通过 JS 桥接调用原生扫描核心。 */
public class MainActivity extends Activity {
    private WebView web;
    private final ExecutorService executor = Executors.newFixedThreadPool(4);

    /** 在页面加载完成后注入桥接适配器，让原版 UI 误以为 pywebview 已就绪。 */
    private static final String BRIDGE_JS =
        "(function(){\n" +
        "  if (window.__netdiagBridgeInjected) return;\n" +
        "  window.__netdiagBridgeInjected = true;\n" +
        "  var nextId = 0, callbacks = {};\n" +
        "  window.__netdiagResolve = function(cid, raw) {\n" +
        "    var cb = callbacks[cid]; if (!cb) return; delete callbacks[cid];\n" +
        "    if (raw.ok) cb.resolve(raw.data); else cb.reject(new Error(raw.error));\n" +
        "  };\n" +
        "  function invoke(method, payload) {\n" +
        "    return new Promise(function(resolve, reject) {\n" +
        "      var cid = 'cb' + (++nextId);\n" +
        "      callbacks[cid] = { resolve: resolve, reject: reject };\n" +
        "      try { NetDiagNative.call(method, cid, JSON.stringify(payload || {})); }\n" +
        "      catch (e) { delete callbacks[cid]; reject(e); }\n" +
        "    });\n" +
        "  }\n" +
        "  window.pywebview = { api: {\n" +
        "    scanIp: function(p) { return invoke('scanIp', p); },\n" +
        "    scanPorts: function(p) { return invoke('scanPorts', p); },\n" +
        "    trace: function(p) { return invoke('trace', p); },\n" +
        "    largePing: function(p) { return invoke('largePing', p); },\n" +
        "    longPing: function(p) { return invoke('longPing', p); }\n" +
        "  }};\n" +
        "  window.dispatchEvent(new Event('pywebviewready'));\n" +
        "})();";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        web = new WebView(this);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setTextZoom(95);

        web.addJavascriptInterface(new Bridge(), "NetDiagNative");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                view.evaluateJavascript(versionJs(), null);
                view.evaluateJavascript(BRIDGE_JS, null);
            }
        });
        web.loadUrl("file:///android_asset/index.html");
    }

    /** 从 APK 包元数据读取版本号并同步显示到页面。 */
    private String versionJs() {
        String ver;
        try {
            ver = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            ver = "1.0.1";
        }
        if (ver == null || ver.isEmpty()) ver = "1.0.1";
        String label = "v" + ver;
        return "(function(){"
            + "var v=" + JSONObject.quote(label) + ";"
            + "window.NETDIAG_VERSION=v;"
            + "document.title='NetDiag '+v+' · 网络诊断工具';"
            + "var e=document.getElementById('app-version');if(e)e.textContent=v;"
            + "var f=document.querySelector('footer');if(f&&f.textContent.indexOf(v)<0)"
            + "f.textContent=f.textContent+' · '+v;"
            + "})();";
    }

    @Override
    public void onBackPressed() {
        finish();
    }

    private class Bridge {
        @JavascriptInterface
        public void call(final String method, final String callbackId, final String payloadJson) {
            executor.execute(new Runnable() {
                @Override
                public void run() {
                    String result;
                    try {
                        JSONObject payload = new JSONObject(payloadJson);
                        JSONObject data;
                        if ("scanIp".equals(method)) data = Scanner.scanIp(payload);
                        else if ("scanPorts".equals(method)) data = Scanner.scanPorts(payload);
                        else if ("trace".equals(method)) data = Scanner.trace(payload);
                        else if ("largePing".equals(method)) data = Scanner.largePing(payload);
                        else if ("longPing".equals(method)) data = Scanner.longPing(payload);
                        else throw new IllegalArgumentException("未知接口: " + method);
                        result = "{\"ok\":true,\"data\":" + data.toString() + "}";
                    } catch (final Throwable t) {
                        String msg = t.getMessage() == null ? t.toString() : t.getMessage();
                        result = "{\"ok\":false,\"error\":" + JSONObject.quote(msg) + "}";
                    }
                    final String res = result;
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            web.evaluateJavascript(
                                "window.__netdiagResolve(" + JSONObject.quote(callbackId) + "," + res + ")", null);
                        }
                    });
                }
            });
        }

        @JavascriptInterface
        public void toast(final String msg) {
            runOnUiThread(new Runnable() {
                @Override public void run() { Toast.makeText(MainActivity.this, msg, Toast.LENGTH_SHORT).show(); }
            });
        }
    }
}
