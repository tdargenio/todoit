// The C door between the Swift shell and the embedded Python core (todoit/machost.py).
#ifndef PYBRIDGE_H
#define PYBRIDGE_H

#include <stddef.h>

// Swift services Python can use through the built-in `_todoit_mac` module.
typedef int (*todoit_open_url_fn)(const char *url);
typedef int (*todoit_keychain_set_fn)(const char *key, const void *data, size_t len);
// Returns a malloc'd buffer (freed by the caller) and its length, or NULL when missing.
typedef void *(*todoit_keychain_get_fn)(const char *key, size_t *len);

void todoit_py_callbacks(todoit_open_url_fn open_url, todoit_keychain_set_fn kc_set, todoit_keychain_get_fn kc_get);

// Start Python with the framework at python_home and the app/libraries on the path.
// Returns 0 on success; on failure *error gets a malloc'd message (free it).
int todoit_py_start(const char *python_home, const char *app_path, const char *packages_path, char **error);

// One call from the page: {"id":..,"method":..,"payload":..}. Thread-safe.
void todoit_py_submit(const char *json);

// Replies and events ready for the page, as a JSON list (malloc'd; free it). Thread-safe.
char *todoit_py_drain(void);

#endif
