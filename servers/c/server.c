/*
 * Phone Control Hub — C backend (Core API CLI controller).
 *
 * Implements the Core API command set from docs/API.md as an executable
 * (`adbctl`) instead of an HTTP server: devices, shell, tap, swipe, key,
 * text, screenshot, apps, info.
 *
 * Build & run (C99, POSIX):
 *   gcc -std=c99 -Wall -Wextra -o adbctl server.c
 *   ./adbctl devices
 *   ./adbctl tap -s emulator-5554 540 1200
 *
 * Exit codes: 0 = success, 1 = ADB/device failure, 2 = usage error.
 *
 * NOTE: spawns the `adb` binary; never links ADB internals.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <unistd.h>
#include <sys/wait.h>

#define EXIT_OK      0
#define EXIT_ADB     1
#define EXIT_USAGE   2

#define MAX_ARGS      64
#define MAX_CMDLEN   8192

static const char *HELP =
    "Phone Control Hub (c) — Core API CLI\n"
    "\n"
    "USAGE:\n"
    "    adbctl <COMMAND> [-s SERIAL] [ARGS...]\n"
    "\n"
    "COMMANDS:\n"
    "    devices                        List connected devices\n"
    "    shell   -s SERIAL <command>    Run a shell command on the device\n"
    "    tap     -s SERIAL <x> <y>      Tap the screen\n"
    "    swipe   -s SERIAL <x1> <y1> <x2> <y2> [ms]\n"
    "                                   Swipe gesture (default 300ms)\n"
    "    key     -s SERIAL <keycode>    Press a key (3=HOME 4=BACK 66=ENTER...)\n"
    "    text    -s SERIAL <text>       Type text (URL-encoded automatically)\n"
    "    screenshot -s SERIAL <out.png> Save a screenshot to <out.png>\n"
    "    apps    -s SERIAL              List installed packages\n"
    "    info    -s SERIAL              Show device properties (getprop)\n"
    "\n"
    "EXAMPLES:\n"
    "    adbctl devices\n"
    "    adbctl info -s emulator-5554\n"
    "    adbctl shell -s emulator-5554 \"dumpsys battery\"\n";

/* ------------------------------------------------------------------------ */
/* Running adb                                                              */
/* ------------------------------------------------------------------------ */

/*
 * Run `adb <args>` (argv style), capture stdout, return exit code.
 * On spawn failure returns -1. Output goes to stdout of this process.
 */
static int run_adb(char *const adb_args[]) {
    pid_t pid = fork();
    if (pid < 0) {
        fprintf(stderr, "adb error: fork failed\n");
        return -1;
    }
    if (pid == 0) {
        /* child: wire adb straight to our stdout/stderr */
        execvp("adb", adb_args);
        fprintf(stderr, "adb error: adb binary not found on PATH\n");
        _exit(127);
    }
    int status = 0;
    if (waitpid(pid, &status, 0) < 0) {
        fprintf(stderr, "adb error: waitpid failed\n");
        return -1;
    }
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    return -1;
}

/* Build an argv: "adb", prefix..., NULL */
static void adb_argv(char **out, int max, const char *a1, const char *a2,
                     const char *a3, const char *a4) {
    int n = 0;
    out[n++] = (char *)"adb";
    if (a1) out[n++] = (char *)a1;
    if (a2) out[n++] = (char *)a2;
    if (a3) out[n++] = (char *)a3;
    if (a4) out[n++] = (char *)a4;
    out[n] = NULL;
    (void)max;
}

static int shell_on_device(const char *serial, const char *command) {
    char *argv[5];
    adb_argv(argv, 5, "-s", serial, "shell", command);
    return run_adb(argv);
}

/* ------------------------------------------------------------------------ */
/* Commands                                                                 */
/* ------------------------------------------------------------------------ */

static int cmd_devices(void) {
    char *argv[2];
    adb_argv(argv, 2, "devices", NULL, NULL, NULL);
    return run_adb(argv) == 0 ? EXIT_OK : EXIT_ADB;
}

static int cmd_shell(const char *serial, int argc, char **args) {
    char command[MAX_CMDLEN] = "";
    for (int i = 0; i < argc; i++) {
        if (i > 0) strncat(command, " ", sizeof(command) - strlen(command) - 1);
        strncat(command, args[i], sizeof(command) - strlen(command) - 1);
    }
    if (command[0] == '\0') {
        fprintf(stderr, "usage error: shell needs a command\n");
        return EXIT_USAGE;
    }
    return shell_on_device(serial, command) == 0 ? EXIT_OK : EXIT_ADB;
}

static long parse_long(const char *s, const char *name, int *ok) {
    char *end = NULL;
    long v = strtol(s, &end, 10);
    if (end == s || *end != '\0') {
        fprintf(stderr, "usage error: '%s' must be an integer, got '%s'\n", name, s);
        *ok = 0;
        return 0;
    }
    *ok = 1;
    return v;
}

static int cmd_tap(const char *serial, char **args) {
    int ok = 1;
    long x = parse_long(args[0], "x", &ok);
    long y = ok ? parse_long(args[1], "y", &ok) : 0;
    if (!ok) return EXIT_USAGE;
    char command[128];
    snprintf(command, sizeof(command), "input tap %ld %ld", x, y);
    return shell_on_device(serial, command) == 0 ? EXIT_OK : EXIT_ADB;
}

static int cmd_swipe(const char *serial, int argc, char **args) {
    if (argc < 4 || argc > 5) {
        fprintf(stderr, "usage error: swipe -s SERIAL <x1> <y1> <x2> <y2> [ms]\n");
        return EXIT_USAGE;
    }
    int ok = 1;
    long x1 = parse_long(args[0], "x1", &ok);
    long y1 = ok ? parse_long(args[1], "y1", &ok) : 0;
    long x2 = ok ? parse_long(args[2], "x2", &ok) : 0;
    long y2 = ok ? parse_long(args[3], "y2", &ok) : 0;
    long dur = 300;
    if (ok && argc == 5) dur = parse_long(args[4], "duration", &ok);
    if (!ok) return EXIT_USAGE;
    char command[160];
    snprintf(command, sizeof(command), "input swipe %ld %ld %ld %ld %ld",
             x1, y1, x2, y2, dur);
    return shell_on_device(serial, command) == 0 ? EXIT_OK : EXIT_ADB;
}

static int cmd_key(const char *serial, char **args) {
    int ok = 1;
    long code = parse_long(args[0], "keycode", &ok);
    if (!ok) return EXIT_USAGE;
    char command[64];
    snprintf(command, sizeof(command), "input keyevent %ld", code);
    return shell_on_device(serial, command) == 0 ? EXIT_OK : EXIT_ADB;
}

/* Percent-encode everything outside [A-Za-z0-9-_.~] for `input text`. */
static void urlencode(const char *in, char *out, size_t outsz) {
    size_t o = 0;
    for (const unsigned char *p = (const unsigned char *)in; *p && o + 4 < outsz; p++) {
        if (isalnum(*p) || *p == '-' || *p == '_' || *p == '.' || *p == '~') {
            out[o++] = (char)*p;
        } else {
            o += (size_t)snprintf(out + o, outsz - o, "%%%02X", *p);
        }
    }
    out[o] = '\0';
}

static int cmd_text(const char *serial, int argc, char **args) {
    char joined[MAX_CMDLEN] = "";
    for (int i = 0; i < argc; i++) {
        if (i > 0) strncat(joined, " ", sizeof(joined) - strlen(joined) - 1);
        strncat(joined, args[i], sizeof(joined) - strlen(joined) - 1);
    }
    if (joined[0] == '\0') {
        fprintf(stderr, "usage error: text needs something to type\n");
        return EXIT_USAGE;
    }
    char encoded[MAX_CMDLEN * 3];
    urlencode(joined, encoded, sizeof(encoded));
    char command[MAX_CMDLEN * 3 + 32];
    snprintf(command, sizeof(command), "input text '%s'", encoded);
    return shell_on_device(serial, command) == 0 ? EXIT_OK : EXIT_ADB;
}

static int cmd_screenshot(const char *serial, const char *out_path) {
    /* exec-out avoids the CRLF mangling that plagues `adb shell` on old
     * devices; we use a shell redirect: adb exec-out screencap -p > out.png */
    char cmdline[MAX_CMDLEN];
    snprintf(cmdline, sizeof(cmdline),
             "adb -s '%s' exec-out screencap -p > '%s'", serial, out_path);
    int rc = system(cmdline);
    if (rc != 0) {
        fprintf(stderr, "adb error: screenshot failed (device offline or protected?)\n");
        return EXIT_ADB;
    }
    /* confirm the file is not empty */
    FILE *f = fopen(out_path, "rb");
    if (!f) {
        fprintf(stderr, "write error: cannot open %s\n", out_path);
        return EXIT_ADB;
    }
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    fclose(f);
    if (size <= 0) {
        fprintf(stderr, "adb error: empty screenshot (device protected or offline?)\n");
        return EXIT_ADB;
    }
    printf("saved %s (%ld bytes)\n", out_path, size);
    return EXIT_OK;
}

static int cmd_apps(const char *serial) {
    return shell_on_device(serial, "pm list packages -f") == 0 ? EXIT_OK : EXIT_ADB;
}

static int cmd_info(const char *serial) {
    return shell_on_device(serial, "getprop") == 0 ? EXIT_OK : EXIT_ADB;
}

/* ------------------------------------------------------------------------ */
/* main                                                                     */
/* ------------------------------------------------------------------------ */

int main(int argc, char **argv) {
    if (argc < 2) {
        fputs(HELP, stderr);
        return EXIT_USAGE;
    }

    const char *command = argv[1];
    if (strcmp(command, "-h") == 0 || strcmp(command, "--help") == 0) {
        fputs(HELP, stdout);
        return EXIT_OK;
    }

    /* collect -s SERIAL and positionals from argv[2..] */
    const char *serial = NULL;
    char *pos[MAX_ARGS];
    int npos = 0;
    for (int i = 2; i < argc; i++) {
        if (strcmp(argv[i], "-s") == 0) {
            if (i + 1 >= argc) {
                fprintf(stderr, "usage error: -s requires a serial value\n");
                return EXIT_USAGE;
            }
            serial = argv[++i];
        } else if (npos < MAX_ARGS) {
            pos[npos++] = argv[i];
        }
    }

    int needs_serial = strcmp(command, "devices") != 0;
    if (needs_serial && serial == NULL) {
        fprintf(stderr, "usage error: `%s` requires -s SERIAL (see --help)\n", command);
        return EXIT_USAGE;
    }
    /* devices ignores -s */
    if (!needs_serial) serial = "";

    if (strcmp(command, "devices") == 0)     return cmd_devices();
    if (strcmp(command, "shell") == 0)       return cmd_shell(serial, npos, pos);
    if (strcmp(command, "tap") == 0) {
        if (npos < 2) { fprintf(stderr, "usage error: tap -s SERIAL <x> <y>\n"); return EXIT_USAGE; }
        return cmd_tap(serial, pos);
    }
    if (strcmp(command, "swipe") == 0)       return cmd_swipe(serial, npos, pos);
    if (strcmp(command, "key") == 0) {
        if (npos < 1) { fprintf(stderr, "usage error: key -s SERIAL <keycode>\n"); return EXIT_USAGE; }
        return cmd_key(serial, pos);
    }
    if (strcmp(command, "text") == 0) {
        if (npos < 1) { fprintf(stderr, "usage error: text -s SERIAL <text>\n"); return EXIT_USAGE; }
        return cmd_text(serial, npos, pos);
    }
    if (strcmp(command, "screenshot") == 0) {
        if (npos < 1) { fprintf(stderr, "usage error: screenshot -s SERIAL <out.png>\n"); return EXIT_USAGE; }
        return cmd_screenshot(serial, pos[0]);
    }
    if (strcmp(command, "apps") == 0)        return cmd_apps(serial);
    if (strcmp(command, "info") == 0)        return cmd_info(serial);

    fprintf(stderr, "unknown command: %s\n\n", command);
    fputs(HELP, stderr);
    return EXIT_USAGE;
}
