package android.print;

import android.os.Handler;

/**
 * SDK stubs hide the no-argument constructors of the print result callbacks,
 * while the platform runtime exposes them as public. This package-local bridge
 * keeps the app source compilable against the public SDK.
 */
public final class BioRadarPrintCallbacks {
    private BioRadarPrintCallbacks() {}

    public interface Layout {
        void finished(PrintDocumentInfo info, boolean changed);
        void failed(CharSequence error);
        void cancelled();
    }

    public interface Write {
        void finished(PageRange[] pages);
        void failed(CharSequence error);
        void cancelled();
    }

    public static PrintDocumentAdapter.LayoutResultCallback layout(Handler handler, Layout listener) {
        return new PrintDocumentAdapter.LayoutResultCallback() {
            @Override
            public void onLayoutFinished(PrintDocumentInfo info, boolean changed) {
                handler.post(() -> listener.finished(info, changed));
            }

            @Override
            public void onLayoutFailed(CharSequence error) {
                handler.post(() -> listener.failed(error));
            }

            @Override
            public void onLayoutCancelled() {
                handler.post(listener::cancelled);
            }
        };
    }

    public static PrintDocumentAdapter.WriteResultCallback write(Handler handler, Write listener) {
        return new PrintDocumentAdapter.WriteResultCallback() {
            @Override
            public void onWriteFinished(PageRange[] pages) {
                handler.post(() -> listener.finished(pages));
            }

            @Override
            public void onWriteFailed(CharSequence error) {
                handler.post(() -> listener.failed(error));
            }

            @Override
            public void onWriteCancelled() {
                handler.post(listener::cancelled);
            }
        };
    }
}
