package cn.bioradar.mobile;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;

/** Read-only, per-file URI grants for generated report PDFs. */
public final class ReportPdfProvider extends ContentProvider {
    private static final Pattern PDF_FILE = Pattern.compile("[a-f0-9]{32}\\.pdf");

    @Override
    public boolean onCreate() {
        return true;
    }

    private File file(Uri uri) throws FileNotFoundException {
        String path = uri.getPath();
        if (!"content".equals(uri.getScheme())
            || !(getContext().getPackageName() + ".reports").equals(uri.getAuthority())
            || path == null || !path.matches("/reports/[a-f0-9]{32}\\.pdf")
            || uri.getQuery() != null || uri.getFragment() != null) {
            throw new FileNotFoundException("Unknown report");
        }
        String name = path.substring("/reports/".length());
        if (!PDF_FILE.matcher(name).matches()) throw new FileNotFoundException("Unknown report");
        File file = new File(new File(getContext().getCacheDir(), "reports"), name);
        if (!file.isFile()) throw new FileNotFoundException("Report unavailable");
        return file;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) throw new FileNotFoundException("Read only");
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public String getType(Uri uri) {
        try {
            file(uri);
            return "application/pdf";
        } catch (FileNotFoundException error) {
            return null;
        }
    }

    private static String displayName(File pdf) {
        String name = pdf.getName().replace(".pdf", ".name");
        File label = new File(pdf.getParentFile(), name);
        if (!label.isFile() || label.length() > 1024) return "药研雷达-专题报告.pdf";
        try (FileInputStream stream = new FileInputStream(label)) {
            byte[] bytes = new byte[1024];
            int count = stream.read(bytes);
            String value = new String(bytes, 0, Math.max(0, count), StandardCharsets.UTF_8).trim();
            return value.isEmpty() ? "药研雷达-专题报告.pdf" : value;
        } catch (IOException error) {
            return "药研雷达-专题报告.pdf";
        }
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs,
                        String sortOrder) {
        try {
            File pdf = file(uri);
            String[] columns = projection == null
                ? new String[] { OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE }
                : projection;
            Object[] values = new Object[columns.length];
            for (int i = 0; i < columns.length; i++) {
                if (OpenableColumns.DISPLAY_NAME.equals(columns[i])) values[i] = displayName(pdf);
                else if (OpenableColumns.SIZE.equals(columns[i])) values[i] = pdf.length();
            }
            MatrixCursor result = new MatrixCursor(columns);
            result.addRow(values);
            return result;
        } catch (FileNotFoundException error) {
            return null;
        }
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("Read only");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("Read only");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("Read only");
    }
}
