// Embedded Python for the Mac app: the same start-up Briefcase uses (an isolated config with the
// framework's stdlib, the app and its libraries on the path), plus a tiny built-in module so the
// core can open web pages and use the Keychain through Swift.
#include <Python/Python.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "PyBridge.h"

static todoit_open_url_fn g_open_url = NULL;
static todoit_keychain_set_fn g_kc_set = NULL;
static todoit_keychain_get_fn g_kc_get = NULL;
static PyObject *g_submit = NULL;
static PyObject *g_drain = NULL;

void todoit_py_callbacks(todoit_open_url_fn open_url, todoit_keychain_set_fn kc_set, todoit_keychain_get_fn kc_get) {
    g_open_url = open_url;
    g_kc_set = kc_set;
    g_kc_get = kc_get;
}

// ---------------------------------------------------------------- module _todoit_mac
static PyObject *mac_open_url(PyObject *self, PyObject *args) {
    const char *url;
    if (!PyArg_ParseTuple(args, "s", &url)) return NULL;
    int ok = 0;
    if (g_open_url) {
        Py_BEGIN_ALLOW_THREADS
        ok = g_open_url(url);
        Py_END_ALLOW_THREADS
    }
    return PyBool_FromLong(ok);
}

static PyObject *mac_keychain_set(PyObject *self, PyObject *args) {
    const char *key;
    Py_buffer buf;
    if (!PyArg_ParseTuple(args, "sy*", &key, &buf)) return NULL;
    int ok = 0;
    if (g_kc_set) {
        Py_BEGIN_ALLOW_THREADS
        ok = g_kc_set(key, buf.buf, (size_t)buf.len);
        Py_END_ALLOW_THREADS
    }
    PyBuffer_Release(&buf);
    if (!ok) {
        PyErr_SetString(PyExc_OSError, "Couldn't save to the Keychain");
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyObject *mac_keychain_get(PyObject *self, PyObject *args) {
    const char *key;
    if (!PyArg_ParseTuple(args, "s", &key)) return NULL;
    if (!g_kc_get) Py_RETURN_NONE;
    size_t len = 0;
    void *data;
    Py_BEGIN_ALLOW_THREADS
    data = g_kc_get(key, &len);
    Py_END_ALLOW_THREADS
    if (!data) Py_RETURN_NONE;
    PyObject *out = PyBytes_FromStringAndSize((const char *)data, (Py_ssize_t)len);
    free(data);
    return out;
}

static PyMethodDef mac_methods[] = {
    {"open_url", mac_open_url, METH_VARARGS, "Open a web page in the default browser."},
    {"keychain_set", mac_keychain_set, METH_VARARGS, "Save bytes in the Keychain (empty removes)."},
    {"keychain_get", mac_keychain_get, METH_VARARGS, "Read bytes from the Keychain, or None."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef mac_module = {PyModuleDef_HEAD_INIT, "_todoit_mac", NULL, -1, mac_methods};

static PyObject *PyInit__todoit_mac(void) { return PyModule_Create(&mac_module); }

// ---------------------------------------------------------------- start / call
static char *error_text(const char *what) {
    char buf[2048];
    PyObject *exc = PyErr_GetRaisedException();
    const char *msg = "";
    PyObject *s = exc ? PyObject_Str(exc) : NULL;
    if (s) msg = PyUnicode_AsUTF8(s);
    snprintf(buf, sizeof buf, "%s: %s", what, msg ? msg : "");
    Py_XDECREF(s);
    if (exc) {
        PyErr_SetRaisedException(exc);
        PyErr_Print();  // full traceback to the system log
    }
    return strdup(buf);
}

static int append_path(PyConfig *config, const char *path) {
    wchar_t *w = Py_DecodeLocale(path, NULL);
    if (!w) return -1;
    PyStatus st = PyWideStringList_Append(&config->module_search_paths, w);
    PyMem_RawFree(w);
    return PyStatus_Exception(st) ? -1 : 0;
}

int todoit_py_start(const char *python_home, const char *app_path, const char *packages_path, char **error) {
    PyStatus st;
    PyPreConfig pre;
    PyConfig config;
    char path[4096];

    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    pre.configure_locale = 1;
    st = Py_PreInitialize(&pre);
    if (PyStatus_Exception(st)) { *error = strdup(st.err_msg ? st.err_msg : "Python pre-initialize failed"); return 1; }

    PyConfig_InitIsolatedConfig(&config);
    config.write_bytecode = 0;          // the signed app bundle can't change
    config.buffered_stdio = 0;
    config.install_signal_handlers = 0; // AppKit owns the process
    config.module_search_paths_set = 1;

    wchar_t *home = Py_DecodeLocale(python_home, NULL);
    st = PyConfig_SetString(&config, &config.home, home);
    PyMem_RawFree(home);
    if (PyStatus_Exception(st)) goto fail;

    snprintf(path, sizeof path, "%s/lib/python%d.%d", python_home, PY_MAJOR_VERSION, PY_MINOR_VERSION);
    if (append_path(&config, path)) goto fail_paths;
    snprintf(path, sizeof path, "%s/lib/python%d.%d/lib-dynload", python_home, PY_MAJOR_VERSION, PY_MINOR_VERSION);
    if (append_path(&config, path)) goto fail_paths;
    if (append_path(&config, app_path)) goto fail_paths;
    if (append_path(&config, packages_path)) goto fail_paths;

    if (PyImport_AppendInittab("_todoit_mac", PyInit__todoit_mac) == -1) goto fail_paths;

    st = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(st)) { *error = strdup(st.err_msg ? st.err_msg : "Python initialize failed"); return 1; }

    PyObject *mod = PyImport_ImportModule("todoit.machost");
    if (!mod) { *error = error_text("Couldn't load the ToDo It core"); return 1; }
    g_submit = PyObject_GetAttrString(mod, "submit");
    g_drain = PyObject_GetAttrString(mod, "drain");
    PyObject *start = PyObject_GetAttrString(mod, "start");
    PyObject *r = start ? PyObject_CallNoArgs(start) : NULL;
    Py_XDECREF(start);
    Py_DECREF(mod);
    if (!g_submit || !g_drain || !r) { *error = error_text("Couldn't start the ToDo It core"); return 1; }
    Py_DECREF(r);
    PyEval_SaveThread();  // let the core's own threads run; calls below take the GIL as needed
    return 0;

fail:
    PyConfig_Clear(&config);
    *error = strdup(st.err_msg ? st.err_msg : "Python configuration failed");
    return 1;
fail_paths:
    PyConfig_Clear(&config);
    *error = strdup("Python paths couldn't be set");
    return 1;
}

void todoit_py_submit(const char *json) {
    if (!g_submit) return;
    PyGILState_STATE g = PyGILState_Ensure();
    PyObject *r = PyObject_CallFunction(g_submit, "s", json);
    if (!r) PyErr_Print();
    Py_XDECREF(r);
    PyGILState_Release(g);
}

char *todoit_py_drain(void) {
    if (!g_drain) return strdup("[]");
    PyGILState_STATE g = PyGILState_Ensure();
    char *out = NULL;
    PyObject *r = PyObject_CallNoArgs(g_drain);
    if (r) {
        const char *s = PyUnicode_AsUTF8(r);
        out = strdup(s ? s : "[]");
        Py_DECREF(r);
    } else {
        PyErr_Print();
        out = strdup("[]");
    }
    PyGILState_Release(g);
    return out;
}
