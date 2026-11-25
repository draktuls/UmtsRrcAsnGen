/* PyCrate has no C encoder: this C entry point invokes the real Python codec. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <process.h>
#else
#include <unistd.h>
#endif
#ifndef SIB5_SCRIPT
#define SIB5_SCRIPT "sib5_pycrate.py"
#endif
#ifndef PYCRATE_PYTHON
#define PYCRATE_PYTHON "python"
#endif
#ifdef _WIN32
/* _spawnvp joins argv into a Windows command line; quote each argument using
 * the CRT rules so spaces, quotes and trailing backslashes survive unchanged. */
static char *quote_argument(const char *text) {
    size_t i, j, slashes = 0;
    char *quoted = malloc(2 * strlen(text) + 3), *out = quoted;
    if (!quoted) { perror("malloc"); exit(1); }
    *out++ = '"';
    for (i = 0; text[i]; ++i) {
        if (text[i] == '\\') { ++slashes; continue; }
        for (j = 0; j < slashes * (text[i] == '"' ? 2 : 1); ++j) *out++ = '\\';
        if (text[i] == '"') *out++ = '\\';
        *out++ = text[i];
        slashes = 0;
    }
    for (j = 0; j < slashes * 2; ++j) *out++ = '\\';
    *out++ = '"';
    *out = '\0';
    return quoted;
}
#endif
int main(int argc, char **argv) {
    const char *python = getenv("SIB5_PYTHON");
    const char **args;
    int i;
    if (!python) python = PYCRATE_PYTHON;
    args = calloc((size_t)argc + 2, sizeof(*args));
    if (!args) return 1;
    args[0] = python;
    args[1] = SIB5_SCRIPT;
    for (i = 1; i < argc; ++i) args[i + 1] = argv[i];
#ifdef _WIN32
    for (i = 0; i < argc + 1; ++i) args[i] = quote_argument(args[i]);
    i = (int)_spawnvp(_P_WAIT, python, args);
    if (i == -1) perror(python);
    {
        int n;
        for (n = 0; n < argc + 1; ++n) free((void *)args[n]);
    }
    free(args);
    return i == -1 ? 1 : i;
#else
    execvp(python, (char *const *)args);
    perror(python);
    free(args);
    return 1;
#endif
}
