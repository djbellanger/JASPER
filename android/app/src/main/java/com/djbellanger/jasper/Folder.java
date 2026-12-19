package com.djbellanger.jasper;

import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/** The notes folder (FieldNotes) the person picked once, through Android's folder access. */
final class Folder {
    private Folder() {}

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("jasper", Context.MODE_PRIVATE);
    }

    static Uri tree(Context c) {
        String s = prefs(c).getString("tree", null);
        return s == null ? null : Uri.parse(s);
    }

    static void setTree(Context c, Uri uri) {
        c.getContentResolver().takePersistableUriPermission(uri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        prefs(c).edit().putString("tree", uri.toString()).apply();
    }

    /** The folder's name for the screen, e.g. "FieldNotes", or "" if none is picked. */
    static String name(Context c) {
        Uri t = tree(c);
        if (t == null) return "";
        String id = DocumentsContract.getTreeDocumentId(t);
        int i = Math.max(id.lastIndexOf('/'), id.lastIndexOf(':'));
        return i >= 0 ? id.substring(i + 1) : id;
    }

    static final class Child {
        String id, name;
        boolean dir;
    }

    static List<Child> children(Context c, Uri tree, String parentId) {
        List<Child> out = new ArrayList<>();
        Uri kids = DocumentsContract.buildChildDocumentsUriUsingTree(tree, parentId);
        String[] cols = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE};
        try (Cursor cur = c.getContentResolver().query(kids, cols, null, null, null)) {
            while (cur != null && cur.moveToNext()) {
                Child k = new Child();
                k.id = cur.getString(0);
                k.name = cur.getString(1);
                k.dir = Document.MIME_TYPE_DIR.equals(cur.getString(2));
                out.add(k);
            }
        } catch (Exception e) {
            // folder gone or permission lost: no children
        }
        return out;
    }

    static String readText(ContentResolver r, Uri doc) throws Exception {
        try (InputStream in = r.openInputStream(doc)) {
            if (in == null) return "";
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
            return b.toString("UTF-8");
        }
    }

    private static Child find(Context c, Uri t, String parentId, String name, boolean dir) {
        for (Child k : children(c, t, parentId)) if (k.dir == dir && name.equals(k.name)) return k;
        return null;
    }

    /** The notes folder as JASPER's store: names(), read(path), write(name, text). Same contract as the
     *  engine's FolderStore (jasper/notes.py). Settings files are only read, except the shared ones writeSetting
     *  writes. */
    public static final class Store {
        private final Context c;

        Store(Context c) { this.c = c.getApplicationContext(); }

        public String[] names() {
            List<String> out = new ArrayList<>();
            Uri t = tree(c);
            if (t != null) {
                for (Child k : children(c, t, DocumentsContract.getTreeDocumentId(t))) if (!k.dir) out.add(k.name);
            }
            return out.toArray(new String[0]);
        }

        public String read(String path) {
            Uri t = tree(c);
            if (t == null || path == null) return "";
            try {
                String parent = DocumentsContract.getTreeDocumentId(t);
                String[] parts = path.split("/");
                for (int i = 0; i < parts.length - 1; i++) {
                    Child d = find(c, t, parent, parts[i], true);
                    if (d == null) return "";
                    parent = d.id;
                }
                Child f = find(c, t, parent, parts[parts.length - 1], false);
                return f == null ? "" : readText(c.getContentResolver(), DocumentsContract.buildDocumentUriUsingTree(t, f.id));
            } catch (Exception e) {
                return "";
            }
        }

        /** Writes settings/name (making settings/ if needed): for the few settings every device shares, such as
         *  JASPER's voice (settings/jasper-voice.json). */
        public boolean writeSetting(String name, String text) {
            Uri t = tree(c);
            if (t == null || name == null || name.contains("/")) return false;
            try {
                Uri root = DocumentsContract.buildDocumentUriUsingTree(t, DocumentsContract.getTreeDocumentId(t));
                Child d = find(c, t, DocumentsContract.getTreeDocumentId(t), "settings", true);
                Uri dir = d != null ? DocumentsContract.buildDocumentUriUsingTree(t, d.id)
                        : DocumentsContract.createDocument(c.getContentResolver(), root, Document.MIME_TYPE_DIR, "settings");
                if (dir == null) return false;
                String dirId = DocumentsContract.getDocumentId(dir);
                Child f = find(c, t, dirId, name, false);
                Uri doc = f != null ? DocumentsContract.buildDocumentUriUsingTree(t, f.id)
                        : DocumentsContract.createDocument(c.getContentResolver(), dir, "application/octet-stream", name);
                if (doc == null) return false;
                try (OutputStream out = c.getContentResolver().openOutputStream(doc, "wt")) {
                    if (out == null) return false;
                    out.write(text.getBytes(StandardCharsets.UTF_8));
                }
                return true;
            } catch (Exception e) {
                return false;
            }
        }

        public boolean write(String name, String text) {
            Uri t = tree(c);
            if (t == null || name == null || name.contains("/")) return false;
            try {
                String root = DocumentsContract.getTreeDocumentId(t);
                Child f = find(c, t, root, name, false);
                Uri doc = f != null ? DocumentsContract.buildDocumentUriUsingTree(t, f.id)
                        : DocumentsContract.createDocument(c.getContentResolver(),
                                DocumentsContract.buildDocumentUriUsingTree(t, root), "application/octet-stream", name);
                if (doc == null) return false;
                try (OutputStream out = c.getContentResolver().openOutputStream(doc, "wt")) {
                    if (out == null) return false;
                    out.write(text.getBytes(StandardCharsets.UTF_8));
                }
                return true;
            } catch (Exception e) {
                return false;
            }
        }
    }
}
