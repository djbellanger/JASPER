package com.djbellanger.jasper;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/** Hands the downloaded update APK to Android's installer (read only). */
public class UpdateProvider extends ContentProvider {
    static final String AUTHORITY = "com.djbellanger.jasper.update";
    static final String APK = "application/vnd.android.package-archive";

    static Uri uri() {
        return Uri.parse("content://" + AUTHORITY + "/JASPER.apk");
    }

    @Override public boolean onCreate() { return true; }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File f = Updater.apkFile(getContext());
        if (!f.exists()) throw new FileNotFoundException("No update downloaded");
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] p, String s, String[] a, String o) {
        File f = Updater.apkFile(getContext());
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{"JASPER.apk", f.length()});
        return c;
    }

    @Override public String getType(Uri uri) { return APK; }
    @Override public Uri insert(Uri uri, ContentValues v) { return null; }
    @Override public int delete(Uri uri, String s, String[] a) { return 0; }
    @Override public int update(Uri uri, ContentValues v, String s, String[] a) { return 0; }
}
