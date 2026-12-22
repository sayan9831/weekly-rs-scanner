package com.sayan9831.weeklyrsscanner;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.ContentValues;
import android.net.Uri;
import android.content.Intent;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.URLUtil;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.OutputStream;
import java.util.Base64;

public class MainActivity extends Activity {
    private WebView webView;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        webView = new WebView(this);
        setContentView(webView);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);

        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(webView, true);

        webView.addJavascriptInterface(new DownloadBridge(), "AndroidDownloads");
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(
                    WebView view,
                    android.webkit.WebResourceRequest request
            ) {
                Uri uri = request.getUrl();
                Uri appUri = Uri.parse(BuildConfig.APP_URL);
                if ("https".equals(uri.getScheme())
                        && appUri.getHost() != null
                        && appUri.getHost().equalsIgnoreCase(uri.getHost())) {
                    return false;
                }
                startActivity(new Intent(Intent.ACTION_VIEW, uri));
                return true;
            }
        });
        webView.setWebChromeClient(new WebChromeClient());
        webView.setDownloadListener(new ScannerDownloadListener());
        webView.loadUrl(BuildConfig.APP_URL);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }

    private final class ScannerDownloadListener implements DownloadListener {
        @Override
        public void onDownloadStart(
                String url,
                String userAgent,
                String contentDisposition,
                String mimeType,
                long contentLength
        ) {
            String filename = URLUtil.guessFileName(url, contentDisposition, mimeType);
            if (url.startsWith("blob:")) {
                downloadBlob(url, filename, mimeType);
            } else {
                downloadUrl(url, userAgent, filename, mimeType);
            }
        }
    }

    private void downloadUrl(String url, String userAgent, String filename, String mimeType) {
        try {
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
            request.setTitle(filename);
            request.setMimeType(mimeType);
            request.setNotificationVisibility(
                    DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED
            );
            request.setDestinationInExternalPublicDir(
                    Environment.DIRECTORY_DOWNLOADS,
                    filename
            );
            request.addRequestHeader("User-Agent", userAgent);
            String cookie = CookieManager.getInstance().getCookie(url);
            if (cookie != null) {
                request.addRequestHeader("Cookie", cookie);
            }
            DownloadManager manager = (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
            manager.enqueue(request);
            Toast.makeText(this, "Downloading " + filename, Toast.LENGTH_SHORT).show();
        } catch (RuntimeException exception) {
            Toast.makeText(this, "Could not start download: " + exception.getMessage(),
                    Toast.LENGTH_LONG).show();
        }
    }

    private void downloadBlob(String url, String filename, String mimeType) {
        String script = "(async()=>{try{"
                + "const r=await fetch(" + JSONObject.quote(url) + ");"
                + "const b=await r.blob();"
                + "const fr=new FileReader();"
                + "fr.onload=()=>AndroidDownloads.save("
                + "fr.result.split(',')[1],"
                + JSONObject.quote(filename) + ","
                + JSONObject.quote(mimeType) + ");"
                + "fr.readAsDataURL(b);"
                + "}catch(e){console.error(e);"
                + "AndroidDownloads.failed(String(e));}})();";
        webView.evaluateJavascript(script, null);
    }

    private final class DownloadBridge {
        @JavascriptInterface
        public void save(String encoded, String filename, String mimeType) {
            try {
                byte[] contents = Base64.getDecoder().decode(encoded);
                ContentValues values = new ContentValues();
                values.put(MediaStore.Downloads.DISPLAY_NAME, safeFilename(filename));
                values.put(MediaStore.Downloads.MIME_TYPE, mimeType);
                values.put(
                        MediaStore.Downloads.RELATIVE_PATH,
                        Environment.DIRECTORY_DOWNLOADS + "/WeeklyRSScanner"
                );
                values.put(MediaStore.Downloads.IS_PENDING, 1);
                Uri uri = getContentResolver().insert(
                        MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                        values
                );
                if (uri == null) {
                    throw new IllegalStateException("Could not create the download file.");
                }
                try (OutputStream output = getContentResolver().openOutputStream(uri)) {
                    if (output == null) {
                        throw new IllegalStateException("Could not open the download file.");
                    }
                    output.write(contents);
                }
                values.clear();
                values.put(MediaStore.Downloads.IS_PENDING, 0);
                getContentResolver().update(uri, values, null, null);
                runOnUiThread(() ->
                        Toast.makeText(MainActivity.this, "Saved to Downloads",
                                Toast.LENGTH_SHORT).show()
                );
            } catch (Exception exception) {
                failed(exception.getMessage());
            }
        }

        @JavascriptInterface
        public void failed(String reason) {
            runOnUiThread(() ->
                    Toast.makeText(MainActivity.this, "Download failed: " + reason,
                            Toast.LENGTH_LONG).show()
            );
        }
    }

    private String safeFilename(String filename) {
        if (filename == null || filename.isEmpty()) {
            return "Weekly_RS_signals.csv";
        }
        return filename.replace("/", "_").replace("\\", "_");
    }
}
